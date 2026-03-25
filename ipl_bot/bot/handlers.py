import logging
from datetime import datetime, timezone
from functools import wraps
from typing import Callable

import pytz
from telegram import Update
from telegram.ext import ContextTypes

import database.matches as db_matches
import database.polls as db_polls
import database.points as db_points
from config import ADMIN_USER_IDS, GROUP_CHAT_ID, TIMEZONE
from bot.poll_manager import create_match_poll, process_match_result
from bot.stats import format_leaderboard, format_user_stats, format_weekly_stats

logger = logging.getLogger(__name__)
IST = pytz.timezone(TIMEZONE)


# ── Admin guard ──────────────────────────────────────────────────────────────

def admin_only(func: Callable) -> Callable:
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id not in ADMIN_USER_IDS:
            await update.message.reply_text("⛔ You are not authorized to use this command.")
            return
        return await func(update, context)
    return wrapper


def _register_user(update: Update, conn) -> None:
    user = update.effective_user
    if user:
        db_points.upsert_known_user(conn, user.id, user.username, user.first_name)


# ── /start ────────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn = context.bot_data["conn"]
    _register_user(update, conn)
    await update.message.reply_text(
        "🏏 *IPL Prediction Bot is active!*\n\n"
        "Vote on match polls before they close and earn points!\n\n"
        "📌 Commands:\n"
        "  /join — Register yourself for predictions\n"
        "  /schedule — Upcoming matches\n"
        "  /mystats — Your points & vote history\n"
        "  /leaderboard — Overall standings\n"
        "  /weeklystats — This week's summary\n"
        "  /results <match\\_number> — Votes for a match\n"
        "  /help — This message",
        parse_mode="Markdown",
    )


# ── /join ─────────────────────────────────────────────────────────────────────

async def cmd_join(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Any group member sends /join once to register for predictions."""
    conn = context.bot_data["conn"]
    _register_user(update, conn)
    user = update.effective_user
    name = f"@{user.username}" if user.username else user.first_name
    await update.message.reply_text(
        f"✅ *{name}* you're registered for IPL predictions!\n"
        f"You'll be tracked for all polls from now on.\n"
        f"_(Your ID: `{user.id}`)_",
        parse_mode="Markdown",
    )


async def cmd_chatid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Helper to discover chat ID and user ID — use once then remove from config."""
    chat = update.effective_chat
    user = update.effective_user
    await update.message.reply_text(
        f"📋 *IDs for config.py*\n\n"
        f"`GROUP_CHAT_ID = {chat.id}`\n"
        f"`ADMIN_USER_IDS = [{user.id}]`\n\n"
        f"_(Chat type: {chat.type})_",
        parse_mode="Markdown",
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn = context.bot_data["conn"]
    _register_user(update, conn)
    await update.message.reply_text(
        "📋 *IPL Prediction Bot Commands*\n\n"
        "*User Commands:*\n"
        "  /join — Register yourself (do this once before season starts!)\n"
        "  /schedule — Next 10 upcoming matches\n"
        "  /mystats — Your points & prediction history\n"
        "  /leaderboard — Top predictors\n"
        "  /weeklystats — This week's match results & scores\n"
        "  /results <match\\_number> — See votes for a match\n\n"
        "*Admin Commands:*\n"
        "  /setwinner <match\\_number> <TEAM> — Declare match winner & calculate points\n"
        "  /createpoll <match\\_number> — Manually create poll for a match\n"
        "  /addmember <user\\_id> <name> — Pre-register a member by their Telegram ID\n\n"
        "⚡ Polls auto-open 30 mins before match and auto-close 15 mins before start.",
        parse_mode="Markdown",
    )


# ── /schedule ─────────────────────────────────────────────────────────────────

async def cmd_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn = context.bot_data["conn"]
    _register_user(update, conn)
    matches = db_matches.get_upcoming_matches(conn, limit=10)
    if not matches:
        await update.message.reply_text("No upcoming matches found.")
        return

    lines = ["🗓 *Upcoming IPL Matches*\n"]
    for m in matches:
        match_dt = datetime.fromisoformat(m["match_time"]).replace(tzinfo=timezone.utc)
        match_ist = match_dt.astimezone(IST)
        date_str = match_ist.strftime("%d %b %Y, %I:%M %p IST")
        winner_tag = f"  🏆 {m['winner']}" if m.get("winner") else ""
        lines.append(
            f"*Match {m['match_number']}:* {m['team1']} vs {m['team2']}\n"
            f"  📍 {m.get('venue', 'TBD')}  |  🕐 {date_str}{winner_tag}"
        )

    await update.message.reply_text("\n\n".join(lines), parse_mode="Markdown")


# ── /mystats ──────────────────────────────────────────────────────────────────

async def cmd_mystats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn = context.bot_data["conn"]
    _register_user(update, conn)
    user = update.effective_user
    total = db_points.get_user_total_points(conn, user.id)
    history = db_points.get_user_vote_history(conn, user.id)
    msg = format_user_stats(user.first_name, total, history)
    await update.message.reply_text(msg, parse_mode="Markdown")


# ── /leaderboard ──────────────────────────────────────────────────────────────

async def cmd_leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn = context.bot_data["conn"]
    _register_user(update, conn)
    rows = db_points.get_leaderboard(conn)
    msg = format_leaderboard(rows)
    await update.message.reply_text(msg, parse_mode="Markdown")


# ── /results <match_number> ───────────────────────────────────────────────────

async def cmd_results(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn = context.bot_data["conn"]
    _register_user(update, conn)

    if not context.args:
        await update.message.reply_text("Usage: /results <match_number>")
        return

    try:
        match_number = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Please provide a valid match number.")
        return

    match = db_matches.get_match_by_number(conn, match_number)
    if not match:
        await update.message.reply_text(f"Match {match_number} not found.")
        return

    votes = db_points.get_votes_for_match(conn, match["id"])
    if not votes:
        await update.message.reply_text(
            f"No votes recorded yet for Match {match_number}."
        )
        return

    t1_voters = [v for v in votes if v["voted_for"] == match["team1"]]
    t2_voters = [v for v in votes if v["voted_for"] == match["team2"]]

    def display_name(v):
        return f"@{v['username']}" if v.get("username") else v.get("first_name", "Unknown")

    lines = [
        f"📊 *Match {match_number}: {match['team1']} vs {match['team2']}*\n",
        f"🔵 *{match['team1']}* ({len(t1_voters)} votes)",
    ]
    lines += [f"  • {display_name(v)}" for v in t1_voters] or ["  • (none)"]
    lines += [f"\n🔴 *{match['team2']}* ({len(t2_voters)} votes)"]
    lines += [f"  • {display_name(v)}" for v in t2_voters] or ["  • (none)"]

    if match.get("winner"):
        lines.append(f"\n🏆 *Winner:* {match['winner']}")

    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


# ── /weeklystats ──────────────────────────────────────────────────────────────

async def cmd_weeklystats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn = context.bot_data["conn"]
    _register_user(update, conn)
    msg = _build_weekly_stats_message(conn)
    await update.message.reply_text(msg, parse_mode="Markdown")


def _build_weekly_stats_message(conn) -> str:
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    # current week Monday 00:00 UTC
    days_since_monday = now.weekday()
    week_start = (now - timedelta(days=days_since_monday)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    week_end = week_start + timedelta(days=7)

    ledger_rows = db_points.get_ledger_in_range(
        conn, week_start.isoformat(), week_end.isoformat()
    )
    overall = db_points.get_leaderboard(conn)
    week_label = f"{week_start.strftime('%d %b')} – {(week_end - timedelta(days=1)).strftime('%d %b %Y')}"
    return format_weekly_stats(ledger_rows, overall, week_label)


# ── /setwinner <match_number> <TEAM>  (admin only) ────────────────────────────

@admin_only
async def cmd_setwinner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn = context.bot_data["conn"]

    if len(context.args) < 2:
        await update.message.reply_text(
            "Usage: /setwinner <match_number> <TEAM_NAME>\n"
            "Example: /setwinner 1 RCB"
        )
        return

    try:
        match_number = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Match number must be an integer.")
        return

    winner_team = context.args[1].upper()

    match = db_matches.get_match_by_number(conn, match_number)
    if not match:
        await update.message.reply_text(f"Match {match_number} not found in database.")
        return

    valid_teams = {match["team1"].upper(), match["team2"].upper()}
    if winner_team not in valid_teams:
        await update.message.reply_text(
            f"Invalid team. Valid options: {match['team1']} or {match['team2']}"
        )
        return

    if match.get("result_declared"):
        await update.message.reply_text(
            f"Result for Match {match_number} has already been declared."
        )
        return

    # Find actual cased winner name
    winner = match["team1"] if match["team1"].upper() == winner_team else match["team2"]

    db_matches.set_match_winner(conn, match["id"], winner)
    await update.message.reply_text(
        f"✅ Winner recorded: *{winner}* wins Match {match_number}. Calculating points...",
        parse_mode="Markdown",
    )

    summary = await process_match_result(context.bot, conn, match["id"])
    await context.bot.send_message(
        chat_id=GROUP_CHAT_ID, text=summary, parse_mode="Markdown"
    )


# ── /createpoll <match_number>  (admin only) ──────────────────────────────────

@admin_only
async def cmd_createpoll(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn = context.bot_data["conn"]

    if not context.args:
        await update.message.reply_text("Usage: /createpoll <match_number>")
        return

    try:
        match_number = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Match number must be an integer.")
        return

    match = db_matches.get_match_by_number(conn, match_number)
    if not match:
        await update.message.reply_text(f"Match {match_number} not found.")
        return

    if db_polls.poll_exists_for_match(conn, match["id"]):
        await update.message.reply_text(
            f"A poll already exists for Match {match_number}."
        )
        return

    await create_match_poll(context.bot, conn, match)
    await update.message.reply_text(f"✅ Poll created for Match {match_number}!")


# ── /addmember <user_id> <first_name> [username]  (admin only) ────────────────

@admin_only
async def cmd_addmember(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Pre-register a group member so they're eligible for missed-vote penalty."""
    conn = context.bot_data["conn"]

    if len(context.args) < 2:
        await update.message.reply_text(
            "Usage: /addmember <user\\_id> <first\\_name> \\[username\\]\n"
            "Example: /addmember 123456789 Rahul rahul\\_ipl\n\n"
            "Run this for every group member before the season starts.",
            parse_mode="Markdown",
        )
        return

    try:
        user_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("user_id must be a number (Telegram user ID).")
        return

    first_name = context.args[1]
    username = context.args[2] if len(context.args) > 2 else None

    db_points.upsert_known_user(conn, user_id, username, first_name)
    display = f"@{username}" if username else first_name
    await update.message.reply_text(f"✅ Registered: {display} (ID: `{user_id}`)", parse_mode="Markdown")


# ── Poll answer handler ────────────────────────────────────────────────────────

async def handle_poll_answer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Fires when a user votes in a non-anonymous poll."""
    answer = update.poll_answer
    if not answer.option_ids:
        # User retracted vote — we keep their first locked vote, do nothing
        return

    conn = context.bot_data["conn"]
    poll_record = db_polls.get_poll_by_telegram_id(conn, answer.poll_id)
    if not poll_record:
        return  # Poll not tracked by us

    if poll_record["status"] != "open":
        return  # Poll already closed

    match = db_matches.get_match_by_id(conn, poll_record["match_id"])
    if not match:
        return

    # Map Telegram option index (0 or 1) to team name
    options = [match["team1"], match["team2"]]
    voted_for = options[answer.option_ids[0]]

    user = answer.user
    db_points.upsert_known_user(conn, user.id, user.username, user.first_name)
    recorded = db_points.record_vote(
        conn, match["id"], user.id, user.username, user.first_name, voted_for
    )

    if not recorded:
        # User already voted — first vote is locked, silently ignore
        logger.info("User %s tried to change vote for match %s — ignored.", user.id, match["id"])


# ── Any message → register user ───────────────────────────────────────────────

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    conn = context.bot_data["conn"]
    _register_user(update, conn)
