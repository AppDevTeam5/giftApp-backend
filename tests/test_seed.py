"""
The shared festival seed can be run more than once.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import seed_festivals
from db import SpecialDay, db

EXPECTED = {
    "New Year": (["2026-01-01"], True),
    "Lunar New Year": (["2026-02-17", "2027-02-06"], False),
    "Valentine's Day": (["2026-02-14"], True),
    "Mother's Day": (["2026-05-10", "2027-05-09"], False),
    "Father's Day": (["2026-06-21", "2027-06-20"], False),
    "Dragon Boat Festival": (["2026-06-19", "2027-06-09"], False),
    "Mid-Autumn Festival": (["2026-09-25", "2027-09-15"], False),
    "Halloween": (["2026-10-31"], True),
    "Thanksgiving": (["2026-11-26", "2027-11-25"], False),
    "Juneteenth": (["2026-06-19"], True),
    "Hanukkah begins": (["2026-12-04", "2027-12-24"], False),
    "Christmas": (["2026-12-25"], True),
    "Kwanzaa begins": (["2026-12-26"], True),
}


def test_seed_festivals_is_idempotent(app):
    """
    The first run inserts each festival once, and the second run inserts nothing
    """
    personal = SpecialDay(
        user_id=None,
        name="Not a festival",
        date=seed_festivals.on(2026, 4, 1),
        recurring=False,
    )
    # A shared row the script does not know about must be left in place.
    with app.app_context():
        db.session.add(personal)
        db.session.commit()

    first = seed_festivals.seed_festivals(app)
    second = seed_festivals.seed_festivals(app)
    assert first == len(seed_festivals.FESTIVALS)
    assert second == 0

    with app.app_context():
        rows = SpecialDay.query.filter(SpecialDay.name != "Not a festival").all()
        assert len(rows) == len(seed_festivals.FESTIVALS)
        grouped = {}
        for row in rows:
            grouped.setdefault(row.name, []).append(row)
        assert set(grouped) == set(EXPECTED)
        for name, (dates, recurring) in EXPECTED.items():
            found = grouped[name]
            assert sorted(day.date.isoformat() for day in found) == dates
            assert all(day.recurring is recurring for day in found)
            assert all(day.user_id is None for day in found)
        leftover = SpecialDay.query.filter_by(name="Not a festival").one()
        assert leftover.date.isoformat() == "2026-04-01"
