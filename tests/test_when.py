"""Reminder times in everyday words. Run: python -m tests.test_when"""
from datetime import datetime

from backend.desktop import parse_when

NOW = datetime(2026, 12, 21, 14, 30)  # a Monday afternoon


def check():
    cases = {
        "2026-12-25T09:00": datetime(2026, 12, 25, 9, 0),
        "tomorrow 6pm": datetime(2026, 12, 22, 18, 0),
        "tomorrow at 6:30 pm": datetime(2026, 12, 22, 18, 30),
        "tomorrow": datetime(2026, 12, 22, 9, 0),
        "tomorrow morning": datetime(2026, 12, 22, 9, 0),
        "day after tomorrow 10am": datetime(2026, 12, 23, 10, 0),
        "today 5pm": datetime(2026, 12, 21, 17, 0),
        "tonight": datetime(2026, 12, 21, 21, 0),
        "this evening at 7": datetime(2026, 12, 21, 19, 0),
        "in 2 hours": datetime(2026, 12, 21, 16, 30),
        "in 10 minutes": datetime(2026, 12, 21, 14, 40),
        "in an hour": datetime(2026, 12, 21, 15, 30),
        "in half an hour": datetime(2026, 12, 21, 15, 0),
        "friday 9am": datetime(2026, 12, 25, 9, 0),
        "monday 9am": datetime(2026, 12, 28, 9, 0),  # said on a Monday: next Monday
        "at 6pm": datetime(2026, 12, 21, 18, 0),
        "at 9am": datetime(2026, 12, 22, 9, 0),  # already past today: tomorrow
        "18:00": datetime(2026, 12, 21, 18, 0),
        "noon tomorrow": datetime(2026, 12, 22, 12, 0),
    }
    for said, expected in cases.items():
        got = parse_when(said, NOW)
        assert got == expected, (said, got, expected)
    for unclear in ("sometime", "later", "whenever you like", "at 25pm"):
        assert parse_when(unclear, NOW) is None, (unclear, parse_when(unclear, NOW))
    print("when OK")


if __name__ == "__main__":
    check()
