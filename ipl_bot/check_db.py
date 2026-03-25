import sqlite3
from datetime import datetime, timezone

conn = sqlite3.connect('ipl.db')
conn.row_factory = sqlite3.Row

print('=== MATCH 99 ===')
row = conn.execute('SELECT * FROM matches WHERE match_number=99').fetchone()
print(dict(row) if row else 'NOT FOUND')

print('\n=== POLLS ===')
for r in conn.execute('SELECT * FROM polls ORDER BY id').fetchall():
    print(dict(r))

print('\n=== KNOWN USERS ===')
for r in conn.execute('SELECT * FROM known_users').fetchall():
    print(dict(r))

print(f'\nCurrent UTC: {datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")}')
conn.close()
