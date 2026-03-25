"""
IPL Schedule Seeder
===================
Reads ipl-scehdule.pdf, parses all matches, and inserts them into ipl.db.

Run once (safe to re-run — skips already-inserted match numbers):

    python ipl_schedule.py

Optionally pass a custom PDF or DB path:

    python ipl_schedule.py ipl-scehdule.pdf ipl.db
"""

import re
import sqlite3
import sys
from datetime import datetime

import pytz
import pdfplumber

from database.schema import initialize_db

# Full name → short abbreviation used in polls
TEAM_ABBR = {
    "Royal Challengers Bengaluru": "RCB",
    "Sunrisers Hyderabad":         "SRH",
    "Mumbai Indians":              "MI",
    "Kolkata Knight Riders":       "KKR",
    "Rajasthan Royals":            "RR",
    "Chennai Super Kings":         "CSK",
    "Punjab Kings":                "PBKS",
    "Gujarat Titans":              "GT",
    "Lucknow Super Giants":        "LSG",
    "Delhi Capitals":              "DC",
}

IST = pytz.timezone("Asia/Kolkata")


def parse_row(line: str) -> dict | None:
    """Parse one schedule row into a dict, or return None if not a match row."""
    line = line.strip()
    m = re.match(
        r"^(\d+)\s+(\d{2}/\d{2}/\d{2})\s+\w+\s+(\d{1,2}:\d{2}\s+[AP]M)\s+(.+)$",
        line
    )
    if not m:
        return None

    match_number = int(m.group(1))
    date_str     = m.group(2)          # DD/MM/YY
    time_str     = m.group(3).strip()  # H:MM AM/PM
    rest         = m.group(4).strip()  # "Home Away Venue"

    # Match known team names inside `rest`
    home = away = venue = None
    for full_name in TEAM_ABBR:
        if rest.startswith(full_name):
            home = full_name
            rest = rest[len(full_name):].strip()
            break
    if not home:
        return None

    for full_name in TEAM_ABBR:
        if rest.startswith(full_name):
            away = full_name
            venue = rest[len(full_name):].strip()
            break
    if not away:
        return None

    # Convert DD/MM/YY + H:MM AM/PM (IST) → UTC ISO string
    dt_str = f"{date_str} {time_str}"
    dt_ist = datetime.strptime(dt_str, "%d/%m/%y %I:%M %p")
    dt_ist = IST.localize(dt_ist)
    dt_utc = dt_ist.astimezone(pytz.utc)
    match_time = dt_utc.strftime("%Y-%m-%dT%H:%M:%S")

    return {
        "match_number": match_number,
        "team1":        TEAM_ABBR[home],
        "team2":        TEAM_ABBR[away],
        "match_time":   match_time,
        "venue":        venue,
    }


def seed_schedule(pdf_path: str = "ipl-scehdule.pdf", db_path: str = "ipl.db") -> None:
    initialize_db()

    # Extract all text lines from PDF
    lines = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            lines.extend(text.splitlines())

    matches = [r for line in lines if (r := parse_row(line))]

    if not matches:
        print("ERROR: No matches found in PDF. Check team names mapping.")
        return

    conn = sqlite3.connect(db_path)
    inserted = skipped = 0

    for m in matches:
        existing = conn.execute(
            "SELECT id FROM matches WHERE match_number = ?", (m["match_number"],)
        ).fetchone()
        if existing:
            skipped += 1
            continue
        conn.execute(
            "INSERT INTO matches (match_number, team1, team2, match_time, venue) VALUES (?,?,?,?,?)",
            (m["match_number"], m["team1"], m["team2"], m["match_time"], m["venue"])
        )
        inserted += 1
        print(f"  + Match {m['match_number']:2d}: {m['team1']} vs {m['team2']}  |  {m['match_time']}  |  {m['venue']}")

    conn.commit()
    conn.close()
    print(f"\nDone: {inserted} inserted, {skipped} already existed.")


if __name__ == "__main__":
    pdf_path = sys.argv[1] if len(argv := sys.argv) > 1 else "ipl-scehdule.pdf"
    db_path  = sys.argv[2] if len(sys.argv) > 2 else "ipl.db"
    seed_schedule(pdf_path, db_path)
