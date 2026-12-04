"""
Adds the shared festivals (Christmas, Lunar New Year, Valentine's Day...)
to the database, with their dates for each year.

Run from the src folder:  python ../scripts/seed_festivals.py
"""

import datetime
import os
import sys

# Allow imports from src/ when this file is run as a script
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from app import app
from db import SpecialDay, db

# Fixed calendar dates (month, day). recurring=True so only month/day matter.
# Lunar New Year moves; the date here is a typical reminder, not exact every year.
FESTIVALS = [
    ("New Year's Day", 1, 1),
    ("Lunar New Year", 1, 29),
    ("Valentine's Day", 2, 14),
    ("Halloween", 10, 31),
    ("Christmas Eve", 12, 24),
    ("Christmas", 12, 25),
    ("New Year's Eve", 12, 31),
]


def seed_festivals():
    added = 0
    for name, month, day in FESTIVALS:
        existing = SpecialDay.query.filter_by(user_id=None, name=name).first()
        if existing is not None:
            continue
        day_row = SpecialDay(
            user_id=None,
            name=name,
            date=datetime.date(2000, month, day),
            recurring=True,
        )
        db.session.add(day_row)
        added += 1
    db.session.commit()
    return added


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        count = seed_festivals()
        total = SpecialDay.query.filter_by(user_id=None).count()
        print("Added %s shared festival(s); %s shared special day(s) in total." % (count, total))
