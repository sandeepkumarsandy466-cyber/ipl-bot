import logging
import sqlite3

import pytz
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    PollAnswerHandler,
    filters,
)

from config import (
    BOT_TOKEN, DB_PATH, TIMEZONE,
    WEEKLY_STATS_DAY, WEEKLY_STATS_HOUR, WEEKLY_STATS_MINUTE,
    POLL_OPEN_BEFORE_MINS, POLL_CLOSE_BEFORE_MINS,
)
from database.schema import initialize_db
from bot.handlers import (
    cmd_start, cmd_join, cmd_help, cmd_chatid, cmd_schedule, cmd_mystats,
    cmd_leaderboard, cmd_results, cmd_weeklystats,
    cmd_setwinner, cmd_createpoll, cmd_addmember,
    handle_poll_answer, handle_message,
)
from scheduler.jobs import job_check_polls, job_send_weekly_stats

logging.basicConfig(
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

IST = pytz.timezone(TIMEZONE)


def main() -> None:
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN is not set.")

    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    initialize_db()

    # post_init runs inside PTB's own event loop — safe place to start scheduler
    async def post_init(app: Application) -> None:
        scheduler = AsyncIOScheduler(timezone=IST)
        scheduler.add_job(
            job_check_polls,
            "interval",
            minutes=1,
            id="poll_check",
            kwargs={"bot": app.bot, "conn": conn},
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            job_send_weekly_stats,
            "cron",
            day_of_week=WEEKLY_STATS_DAY,
            hour=WEEKLY_STATS_HOUR,
            minute=WEEKLY_STATS_MINUTE,
            id="weekly_stats",
            kwargs={"bot": app.bot, "conn": conn},
        )
        scheduler.start()
        logger.info("Scheduler started.")

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )
    app.bot_data["conn"] = conn

    # ── Command handlers ──────────────────────────────────────────────────
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("join", cmd_join))
    app.add_handler(CommandHandler("chatid", cmd_chatid))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("schedule", cmd_schedule))
    app.add_handler(CommandHandler("mystats", cmd_mystats))
    app.add_handler(CommandHandler("leaderboard", cmd_leaderboard))
    app.add_handler(CommandHandler("results", cmd_results))
    app.add_handler(CommandHandler("weeklystats", cmd_weeklystats))
    app.add_handler(CommandHandler("setwinner", cmd_setwinner))
    app.add_handler(CommandHandler("createpoll", cmd_createpoll))
    app.add_handler(CommandHandler("addmember", cmd_addmember))

    # ── Poll answer handler ───────────────────────────────────────────────
    app.add_handler(PollAnswerHandler(handle_poll_answer))

    # ── Track all group messages to register users ────────────────────────
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("Bot starting...")
    logger.info("Poll config: opens %d min before match, closes %d min before match",
                POLL_OPEN_BEFORE_MINS, POLL_CLOSE_BEFORE_MINS)
    # run_polling() manages its own event loop — do NOT await or wrap in asyncio.run()
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
