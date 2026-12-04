"""
Proves the design-gap migration upgrades a database that is still on the previous head.
"""

import os
import sqlite3
import subprocess
import sys


def test_upgrade_from_previous_head(tmp_path):
    """
    A row written with only the old special-day columns survives the upgrade
    """
    db_path = tmp_path / "old.db"
    env = os.environ.copy()
    env["DATABASE_FILE"] = str(db_path)
    env["FLASK_APP"] = "app"
    src = os.path.join(os.path.dirname(__file__), "..", "src")
    subprocess.check_call(
        [sys.executable, "-m", "flask", "db", "downgrade", "d4c7b092fa81"],
        cwd=src,
        env=env,
    )
    connection = sqlite3.connect(db_path)
    connection.execute(
        "INSERT INTO special_day (user_id, name, date, recurring) VALUES (NULL, 'Old Day', '2020-01-01', 1)"
    )
    connection.commit()
    connection.close()
    subprocess.check_call(
        [sys.executable, "-m", "flask", "db", "upgrade"],
        cwd=src,
        env=env,
    )
    connection = sqlite3.connect(db_path)
    row = connection.execute(
        "SELECT count_type, pinned FROM special_day WHERE name = 'Old Day'"
    ).fetchone()
    assert row[0] == "yearly"
    assert row[1] in (0, False)
    tables = {
        name
        for (name,) in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    connection.close()
    for name in ("milestone", "checklist_item", "event_task", "vote_option", "vote", "event_moment"):
        assert name in tables
