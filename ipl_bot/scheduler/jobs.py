import logging
from datetime import datetime, timezone, timedelta

import pytz
from telegram import Bot

import database.matches as db_matches
import database.points as db_points
from bot.poll_manager import create_match_poll, close_match_poll
from bot.stats import format_weekly_stats, format_leaderboard
from config import GROUP_CHAT_ID, TIMEZONE

logger = logging.getLogger(__name__)
IST = pytz.timezone(TIMEZONE)


async def job_check_polls(bot: Bot, conn) -> None:
    """
    Runs every minute.
    Order matters: close existing polls FIRST, then open new ones.
    This prevents a poll from being created and immediately closed in the same tick.
    """
    now = datetime.now(timezone.utc)

    # 1. Close polls whose close-window has passed (must run BEFORE open)
    matches_to_close = db_matches.get_matches_needing_poll_close(conn, now)
    for match in matches_to_close:
        try:
            await close_match_poll(bot, conn, match)
        except Exception as e:
            logger.error("Error closing poll for match %s: %s", match["match_number"], e)

    # 2. Open polls whose open-window has passed (newly created polls safe from above close check)
    matches_to_open = db_matches.get_matches_needing_poll_open(conn, now)
    for match in matches_to_open:
        try:
            await create_match_poll(bot, conn, match)
        except Exception as e:
            logger.error("Error creating poll for match %s: %s", match["match_number"], e)


async def job_send_weekly_stats(bot: Bot, conn) -> None:
    """
    Runs every Monday at 09:00 IST.
    Sends weekly prediction standings for the PREVIOUS week.
    """
    now_ist = datetime.now(IST)

    # Previous week: last Monday 00:00 to this Monday 00:00 (IST)
    days_since_monday = now_ist.weekday()  # 0 = Monday
    this_monday_ist = now_ist.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=days_since_monday
    )
    last_monday_ist = this_monday_ist - timedelta(days=7)

    # Convert to UTC for DB queries
    start_utc = last_monday_ist.astimezone(timezone.utc).isoformat()
    end_utc = this_monday_ist.astimezone(timezone.utc).isoformat()

    ledger_rows = db_points.get_ledger_in_range(conn, start_utc, end_utc)
    overall = db_points.get_leaderboard(conn)

    week_label = (
        f"{last_monday_ist.strftime('%d %b')} – "
        f"{(this_monday_ist - timedelta(days=1)).strftime('%d %b %Y')}"
    )

    msg = format_weekly_stats(ledger_rows, overall, week_label)

    await bot.send_message(
        chat_id=GROUP_CHAT_ID,
        text=msg,
        parse_mode="Markdown",
    )
    logger.info("Weekly stats sent for week: %s", week_label)
