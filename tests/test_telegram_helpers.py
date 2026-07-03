from hub_bot.telegram_bot import QuotaTracker, is_allowed, render_deadlines, truncate


def test_is_allowed():
    assert is_allowed({"allowed_telegram_ids": [42]}, 42) is True
    assert is_allowed({"allowed_telegram_ids": [42]}, 7) is False
    assert is_allowed({"allowed_telegram_ids": []}, 42) is False  # deny by default


def test_quota_tracker_counts_per_user():
    q = QuotaTracker(limit=2)
    assert q.allow(1) and q.allow(1)
    assert q.allow(1) is False
    assert q.allow(2) is True  # separate user


def test_truncate():
    assert truncate("x" * 5000, limit=100).endswith("…")
    assert len(truncate("x" * 5000, limit=100)) <= 100
    assert truncate("short") == "short"


def test_render_deadlines_compact():
    env = {"data": [
        {"course": "ECE 380", "name": "Lab 4", "due_date_local": "2026-07-07 12:00 PM EDT",
         "type": "Assignment", "source": "Learn (assignment)"},
    ], "age_minutes": 5, "from_cache": True}
    text = render_deadlines(env)
    assert "ECE 380" in text and "Lab 4" in text and "07-07" in text
    empty = render_deadlines({"data": [], "age_minutes": 0, "from_cache": False})
    assert empty  # friendly "nothing due" message
