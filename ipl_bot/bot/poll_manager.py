import logging
from datetime import datetime, timezone

import pytz
from telegram import Bot

import database.matches as db_matches
import database.polls as db_polls
import database.points as db_points
from config import (
    GROUP_CHAT_ID, TIMEZONE,
    WRONG_VOTE_PENALTY, MISSED_VOTE_PENALTY,
)

logger = logging.getLogger(__name__)
IST = pytz.timezone(TIMEZONE)


async def create_match_poll(bot: Bot, conn, match: dict) -> None:
    """Create a Telegram poll for the given match and record it in DB."""
    if db_polls.poll_exists_for_match(conn, match["id"]):
        logger.info("Poll already exists for match %s, skipping.", match["match_number"])
        return

    question = f"MATCH {match['match_number']}: {match['team1']} vs {match['team2']} — Who will win? 🏏"
    options = [match["team1"], match["team2"]]

    match_dt = datetime.fromisoformat(match["match_time"]).replace(tzinfo=timezone.utc)
    match_ist = match_dt.astimezone(IST)
    date_str = match_ist.strftime("%d %b, %I:%M %p IST")

    msg = await bot.send_poll(
        chat_id=GROUP_CHAT_ID,
        question=question,
        options=options,
        is_anonymous=False,
        allows_multiple_answers=False,
    )

    db_polls.create_poll_record(
        conn,
        match_id=match["id"],
        telegram_poll_id=msg.poll.id,
        message_id=msg.message_id,
        chat_id=GROUP_CHAT_ID,
    )

    await bot.send_message(
        chat_id=GROUP_CHAT_ID,
        text=(
            f"🗳 *Poll is now OPEN for Match {match['match_number']}!*\n"
            f"  {match['team1']} vs {match['team2']}\n"
            f"  📅 {date_str}\n\n"
            f"🔒 *Your FIRST vote is final and cannot be changed.*\n"
            f"_(Telegram may let you switch — but only your first choice counts!)_\n\n"
            f"⏰ Poll closes 30 mins before match start.\n"
            f"Miss the poll = *-100 points*"
        ),
        parse_mode="Markdown",
    )
    logger.info("Created poll for match %s.", match["match_number"])


async def close_match_poll(bot: Bot, conn, match: dict) -> None:
    """Stop the Telegram poll and mark it closed in DB."""
    poll_record = db_polls.get_open_poll_for_match(conn, match["id"])
    if not poll_record:
        logger.info("No open poll found for match %s.", match["match_number"])
        return

    try:
        await bot.stop_poll(
            chat_id=poll_record["chat_id"],
            message_id=poll_record["message_id"],
        )
    except Exception as e:
        logger.warning("Failed to stop poll for match %s: %s", match["match_number"], e)

    db_polls.mark_poll_closed(conn, poll_record["id"])

    match_dt = datetime.fromisoformat(match["match_time"]).replace(tzinfo=timezone.utc)
    match_ist = match_dt.astimezone(IST)
    time_str = match_ist.strftime("%I:%M %p IST")

    await bot.send_message(
        chat_id=GROUP_CHAT_ID,
        text=(
            f"🔒 *Voting CLOSED for Match {match['match_number']}!*\n"
            f"  {match['team1']} 🆚 {match['team2']}\n"
            f"  Starts at {time_str} — good luck everyone! 🏏\n\n"
            f"_(Admin will declare the winner after the match.)_"
        ),
        parse_mode="Markdown",
    )
    logger.info("Closed poll for match %s.", match["match_number"])


async def process_match_result(bot: Bot, conn, match_id: int) -> str:
    """
    Calculate and distribute points for a completed match.
    Returns a formatted summary message string.

    Points logic:
      - Correct vote → share of the entire penalty pool
      - Wrong vote   → WRONG_VOTE_PENALTY (-100)
      - Missed vote  → MISSED_VOTE_PENALTY (-100)
      - Penalty pool = |wrong| * 100 + |missed| * 100
      - Each correct voter gets: floor(penalty_pool / correct_count)
    """
    if db_points.points_already_calculated(conn, match_id):
        logger.info("Points already calculated for match %s.", match_id)
        return "Points already calculated for this match."

    match = db_matches.get_match_by_id(conn, match_id)
    if not match or not match.get("winner"):
        return "Winner not set — cannot calculate points."

    winner = match["winner"]
    loser = match["team2"] if winner == match["team1"] else match["team1"]

    # Eligible = users who existed BEFORE poll was created (regardless of poll status now)
    any_poll_row = conn.execute(
        "SELECT created_at FROM polls WHERE match_id = ? ORDER BY id LIMIT 1", (match_id,)
    ).fetchone()
    if any_poll_row:
        eligible_users = db_points.get_known_users_before(conn, any_poll_row["created_at"])
    else:
        eligible_users = db_points.get_all_known_users(conn)

    votes = db_points.get_votes_for_match(conn, match_id)
    voted_user_ids = {v["telegram_user_id"] for v in votes}

    correct_voters = [v for v in votes if v["voted_for"] == winner]
    wrong_voters = [v for v in votes if v["voted_for"] == loser]
    missed_voters = [u for u in eligible_users if u["telegram_user_id"] not in voted_user_ids]

    correct_count = len(correct_voters)
    wrong_count = len(wrong_voters)
    missed_count = len(missed_voters)
    penalty_pool = (wrong_count * abs(WRONG_VOTE_PENALTY)) + (missed_count * abs(MISSED_VOTE_PENALTY))
    payout = penalty_pool // correct_count if correct_count > 0 else 0

    def display(u):
        return f"@{u['username']}" if u.get("username") else u.get("first_name", "User")

    with conn:  # transaction
        # Wrong voters
        for v in wrong_voters:
            db_points.append_ledger_entry(
                conn, match_id, v["telegram_user_id"],
                "wrong_vote", WRONG_VOTE_PENALTY,
                f"Wrong prediction: voted {loser}, winner was {winner}",
            )

        # Missed voters
        for u in missed_voters:
            db_points.append_ledger_entry(
                conn, match_id, u["telegram_user_id"],
                "missed_vote", MISSED_VOTE_PENALTY,
                f"Did not vote for Match {match['match_number']}",
            )

        # Correct voters
        for v in correct_voters:
            db_points.append_ledger_entry(
                conn, match_id, v["telegram_user_id"],
                "correct_vote", payout,
                f"Correct prediction: {winner} | share of {penalty_pool} pt pool",
            )

        db_matches.mark_result_declared(conn, match_id)

        # Mark poll as processed
        closed_poll = conn.execute(
            "SELECT id FROM polls WHERE match_id = ?", (match_id,)
        ).fetchone()
        if closed_poll:
            db_polls.mark_poll_processed(conn, closed_poll["id"])

    # Build result announcement
    lines = [
        f"🏆 *Match {match['match_number']} Result: {winner} WON!*",
        f"  {match['team1']} 🆚 {match['team2']}\n",
        f"📊 *Points Update:*",
    ]

    if correct_voters:
        names = ", ".join(display(v) for v in correct_voters)
        lines.append(f"  ✅ Correct (+{payout} pts each): {names}")
    else:
        lines.append("  ✅ Correct: Nobody 😬")

    if wrong_voters:
        names = ", ".join(display(v) for v in wrong_voters)
        lines.append(f"  ❌ Wrong ({WRONG_VOTE_PENALTY} pts each): {names}")

    if missed_voters:
        names = ", ".join(display(u) for u in missed_voters)
        lines.append(f"  ⏭️ Missed ({MISSED_VOTE_PENALTY} pts each): {names}")

    lines += [
        f"\n💰 Penalty pool: {penalty_pool} pts → split among {correct_count} correct voter(s)",
        "\nUse /leaderboard to see overall standings! 🏏",
    ]

    return "\n".join(lines)
