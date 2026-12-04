"""
Adds the shared festivals (Christmas, Lunar New Year, Valentine's Day...)
to the database.

Fixed-date festivals are one recurring row. Moving festivals are one row
per year for 2026 and 2027, with recurring set to false.

Run from the project folder:

    python scripts/seed_festivals.py

Running it again does not create duplicates.
"""

import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from app import create_app
from db import SpecialDay, db


def on(year, month, day):
    """
    A calendar date, used so the festival list stays easy to read
    """
    return datetime.date(year, month, day)


# Moving dates, checked against a published calendar:
# Lunar New Year (first day of the lunar year):
#   17 Feb 2026, 6 Feb 2027
#   https://www.timeanddate.com/holidays/common/lunar-new-year
#   2027 is also the day after Lunar New Year's Eve in the State Council
#   notice: https://www.gov.cn/zhengce/content/202611/content_7085101.htm
# Mother's Day (US, second Sunday in May): 10 May 2026, 9 May 2027
# Father's Day (US, third Sunday in June): 21 Jun 2026, 20 Jun 2027
#   https://www.timeanddate.com/holidays/us/2026
#   https://www.timeanddate.com/holidays/us/2027
# Dragon Boat Festival (5th day of the 5th lunar month):
#   19 Jun 2026, 9 Jun 2027
#   https://www.timeanddate.com/holidays/china/dragon-boat-festival
# Mid-Autumn Festival (15th day of the 8th lunar month):
#   25 Sep 2026, 15 Sep 2027
#   https://www.timeanddate.com/holidays/china/mid-autumn-festival
#   15 Sep 2027 is also the State Council's 中秋节 date (same notice as above).
# Thanksgiving (US, fourth Thursday in November): 26 Nov 2026, 25 Nov 2027
#   https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays
# Hanukkah begins at sundown on December 4 (2026) and December 24 (2027).
# https://www.hebcal.com/holidays/chanukah-2026
# https://www.hebcal.com/holidays/chanukah-2027
# Kwanzaa begins December 26: https://nmaahc.si.edu/explore/moments/kwanzaa
# Juneteenth is June 19: https://www.opm.gov/frequently-asked-questions/pay-and-leave-faq/pay-administration/what-are-federal-holidays
FESTIVALS = [
    {"name": "New Year", "date": on(2026, 1, 1), "recurring": True},
    {"name": "Lunar New Year", "date": on(2026, 2, 17), "recurring": False},
    {"name": "Lunar New Year", "date": on(2027, 2, 6), "recurring": False},
    {"name": "Valentine's Day", "date": on(2026, 2, 14), "recurring": True},
    {"name": "Mother's Day", "date": on(2026, 5, 10), "recurring": False},
    {"name": "Mother's Day", "date": on(2027, 5, 9), "recurring": False},
    {"name": "Father's Day", "date": on(2026, 6, 21), "recurring": False},
    {"name": "Father's Day", "date": on(2027, 6, 20), "recurring": False},
    {"name": "Dragon Boat Festival", "date": on(2026, 6, 19), "recurring": False},
    {"name": "Dragon Boat Festival", "date": on(2027, 6, 9), "recurring": False},
    {"name": "Mid-Autumn Festival", "date": on(2026, 9, 25), "recurring": False},
    {"name": "Mid-Autumn Festival", "date": on(2027, 9, 15), "recurring": False},
    {"name": "Halloween", "date": on(2026, 10, 31), "recurring": True},
    {"name": "Thanksgiving", "date": on(2026, 11, 26), "recurring": False},
    {"name": "Thanksgiving", "date": on(2027, 11, 25), "recurring": False},
    {"name": "Juneteenth", "date": on(2026, 6, 19), "recurring": True},
    {"name": "Hanukkah begins", "date": on(2026, 12, 4), "recurring": False},
    {"name": "Hanukkah begins", "date": on(2027, 12, 24), "recurring": False},
    {"name": "Christmas", "date": on(2026, 12, 25), "recurring": True},
    {"name": "Kwanzaa begins", "date": on(2026, 12, 26), "recurring": True},
]


def seed_festivals(app=None):
    """
    Inserts shared SpecialDay rows (user_id is None).

    A row that already exists, matched by name and date, is left alone.
    Returns how many rows were inserted this time.
    """
    if app is None:
        app = create_app()
    inserted = 0
    with app.app_context():
        for row in FESTIVALS:
            existing = SpecialDay.query.filter_by(
                user_id=None,
                name=row["name"],
                date=row["date"],
            ).first()
            if existing is not None:
                continue
            db.session.add(
                SpecialDay(
                    user_id=None,
                    name=row["name"],
                    date=row["date"],
                    recurring=row["recurring"],
                )
            )
            inserted += 1
        db.session.commit()
    return inserted


if __name__ == "__main__":
    print("Inserted %s festival rows" % seed_festivals())
