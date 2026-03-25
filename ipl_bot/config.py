import os
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")          # set via environment variable
GROUP_CHAT_ID = -1003717891003              # Your group's chat ID (negative number)
ADMIN_USER_IDS = [1176765558]               # Your Telegram user ID(s)

DB_PATH = "ipl.db"
TIMEZONE = "Asia/Kolkata"

# Poll timing (in minutes relative to match start)
POLL_OPEN_BEFORE_MINS = 720   # opens 12 hours before match
POLL_CLOSE_BEFORE_MINS = 30   # closes 30 mins before match

# Points
WRONG_VOTE_PENALTY = -100
MISSED_VOTE_PENALTY = -100

# Weekly stats
WEEKLY_STATS_DAY = "mon"
WEEKLY_STATS_HOUR = 9
WEEKLY_STATS_MINUTE = 0
