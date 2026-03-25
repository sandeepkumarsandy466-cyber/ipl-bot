from datetime import datetime, timezone


def _display_name(user: dict) -> str:
    return f"@{user['username']}" if user.get("username") else user.get("first_name", "User")


def format_leaderboard(rows: list[dict]) -> str:
    if not rows:
        return "No participants yet."

    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = ["🏆 *IPL Prediction Leaderboard*\n"]

    for i, row in enumerate(rows, 1):
        medal = medals.get(i, f"  {i}.")
        name = _display_name(row)
        pts = row["total_points"]
        sign = "+" if pts > 0 else ""
        lines.append(f"{medal} {name}: *{sign}{pts} pts*")

    return "\n".join(lines)


def format_user_stats(first_name: str, total: int, history: list[dict]) -> str:
    sign = "+" if total >= 0 else ""
    lines = [
        f"📈 *{first_name}'s Predictions*",
        f"*Total: {sign}{total} pts*",
    ]

    if not history:
        lines.append("\nNo predictions recorded yet.")
        return "\n".join(lines)

    lines.append("\n*Match History:*")
    running = 0
    for h in history:
        m_label = f"M{h['match_number']}: {h['team1']} vs {h['team2']}"
        event = h.get("event_type", "pending")
        pts = h.get("points")

        if event == "correct_vote":
            running += pts
            r_sign = "+" if running >= 0 else ""
            lines.append(f"  ✅ {m_label} — voted *{h['voted_for']}* (+{pts} pts) → *{r_sign}{running}*")
        elif event == "wrong_vote":
            running += pts
            r_sign = "+" if running >= 0 else ""
            lines.append(f"  ❌ {m_label} — voted *{h['voted_for']}* ({pts} pts) → *{r_sign}{running}*")
        elif event == "missed_vote":
            running += pts
            r_sign = "+" if running >= 0 else ""
            lines.append(f"  ⏭️ {m_label} — missed ({pts} pts) → *{r_sign}{running}*")
        else:  # pending
            lines.append(f"  ⏳ {m_label} — voted *{h['voted_for']}* _(result pending)_")

    return "\n".join(lines)


def format_weekly_stats(
    ledger_rows: list[dict], overall_rows: list[dict], week_label: str
) -> str:
    lines = [
        f"📊 *IPL Weekly Prediction Stats*",
        f"_Week: {week_label}_\n",
    ]

    if not ledger_rows:
        lines.append("No matches or results this week yet.")
    else:
        # Group by match
        from collections import defaultdict
        by_match: dict[int, list[dict]] = defaultdict(list)
        for row in ledger_rows:
            by_match[row["match_id"]].append(row)

        lines.append("*This Week's Matches:*")
        for match_id, entries in by_match.items():
            sample = entries[0]
            winner_tag = f"🏆 *{sample['winner']}* won" if sample.get("winner") else "⏳ Pending"
            lines.append(
                f"\n  Match {sample['match_number']}: "
                f"{sample['team1']} vs {sample['team2']} — {winner_tag}"
            )
            for e in entries:
                sign = "+" if e["points"] > 0 else ""
                icon = "✅" if e["points"] > 0 else ("❌" if e["event_type"] == "wrong_vote" else "⏭️")
                name = f"@{e['username']}" if e.get("username") else e.get("first_name", "User")
                lines.append(f"    {icon} {name}: {sign}{e['points']} pts")

        # Weekly delta per user
        weekly_totals: dict[int, dict] = {}
        for e in ledger_rows:
            uid = e["telegram_user_id"]
            if uid not in weekly_totals:
                weekly_totals[uid] = {"pts": 0, "username": e.get("username"), "first_name": e.get("first_name")}
            weekly_totals[uid]["pts"] += e["points"]

        sorted_weekly = sorted(weekly_totals.items(), key=lambda x: -x[1]["pts"])
        lines.append("\n*Weekly Points:*")
        for uid, data in sorted_weekly:
            sign = "+" if data["pts"] > 0 else ""
            name = f"@{data['username']}" if data.get("username") else data.get("first_name", "User")
            lines.append(f"  {name}: {sign}{data['pts']} pts this week")

    # Overall standings
    lines.append("\n*Overall Standings:*")
    medals = {0: "🥇", 1: "🥈", 2: "🥉"}
    for i, row in enumerate(overall_rows[:10]):
        medal = medals.get(i, f"  {i + 1}.")
        name = _display_name(row)
        pts = row["total_points"]
        sign = "+" if pts > 0 else ""
        lines.append(f"  {medal} {name}: {sign}{pts} pts")

    return "\n".join(lines)
