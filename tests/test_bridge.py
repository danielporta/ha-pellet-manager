from datetime import datetime, timedelta, timezone

import pytest

from custom_components.pellet_manager.accounting import Ledger
from custom_components.pellet_manager.bridge import MIN_GAP, MIN_LEARN, Bridge

KEY = ["auger", "4", "99", False]
HOUR = 3600


def learn(bridge, hours=MIN_LEARN, kg_per_hour=4.0, scale=1, start=0):
    """Covered samples every 30 min while the counter ticks once an hour."""
    t, counter = start, 8000
    bridge.sample(t, counter, True, False, 0, scale, KEY)
    for step in range(1, 2 * hours + 1):
        t += HOUR / 2
        counter = 8000 + step // 2
        bridge.sample(t, counter, True, True, kg_per_hour / 2, scale, KEY)
    return t, counter


def test_learns_ratio_and_books_a_gap():
    bridge = Bridge()
    assert bridge.ratio() is None
    t, counter = learn(bridge)
    assert bridge.ratio() == pytest.approx(4.0)
    # Data gone for 10 h, counter ran 6 h.
    booking = bridge.sample(t + 10 * HOUR, counter + 6, True, False, 0, 1, KEY)
    assert booking.kg == pytest.approx(24)
    assert (booking.start, booking.end, booking.hours) == (t, t + 10 * HOUR, 6)
    assert bridge.booked_kg == pytest.approx(24)
    assert bridge.booked_s == 10 * HOUR


def test_no_booking_without_ratio_short_gap_or_implausible_counter():
    bridge = Bridge()
    bridge.sample(0, 8000, True, False, 0, 1, KEY)
    assert bridge.sample(10 * HOUR, 8005, True, False, 0, 1, KEY) is None
    assert bridge.rejected == 1  # not learned yet
    bridge = Bridge()
    t, counter = learn(bridge)
    # Shorter than MIN_GAP: stays uncounted, as before.
    assert bridge.sample(t + MIN_GAP - 1, counter + 1, True, False, 0, 1, KEY) is None
    t += MIN_GAP - 1
    counter += 1
    # More counter hours than elapsed time plus one: rejected.
    assert bridge.sample(t + 2 * HOUR, counter + 4, True, False, 0, 1, KEY) is None
    t += 2 * HOUR
    counter += 4
    # Counter reset: rejected, new anchor.
    assert bridge.sample(t + 2 * HOUR, 3, True, False, 0, 1, KEY) is None
    assert bridge.rejected == 2 and bridge.hours == 3
    # Invalid or missing readings keep the anchor.
    assert bridge.sample(t + 3 * HOUR, None, True, False, 0, 1, KEY) is None
    assert bridge.sample(t + 3 * HOUR, 5, False, False, 0, 1, KEY) is None
    assert bridge.hours == 3


def test_ratio_scales_with_capacity_and_resets_on_new_codes():
    bridge = Bridge()
    t, counter = learn(bridge, kg_per_hour=4.0, scale=8.0)
    assert bridge.ratio(8.0) == pytest.approx(4.0)
    assert bridge.ratio(10.0) == pytest.approx(5.0)  # calibration raised
    booking = bridge.sample(t + 5 * HOUR, counter + 2, True, False, 0, 10.0, KEY)
    assert booking.kg == pytest.approx(10)
    bridge.sample(t + 6 * HOUR, counter + 3, True, True, 4, 10.0, ["auger", "4,3"])
    assert bridge.learn_h == 0 and bridge.ratio() is None


def test_persistence():
    bridge = Bridge()
    learn(bridge)
    restored = Bridge.load(bridge.dump())
    assert restored == bridge
    for bad in (None, {"time": "x"}, {"learn_h": -1}, {"unknown": 1}):
        with pytest.raises((ValueError, TypeError)):
            Bridge.load(bad)


def test_backfill_spreads_over_days_and_current_periods():
    tz = timezone(timedelta(hours=1))

    def local(t):
        return datetime.fromtimestamp(t, tz)

    start = datetime(2026, 12, 25, 10, tzinfo=tz).timestamp()
    end = datetime(2026, 12, 26, 23, 30, tzinfo=tz).timestamp()
    ledger = Ledger(stock=100)
    ledger.periods = {
        "day": ("2026-12-26", 5.0),
        "month": ("2026-12", 200.0),
        "year": ("2026", 200.0),
    }
    ledger.daily = {"2026-12-25": [13.0, 30000], "2026-12-26": [5.0, 20000]}
    ledger.backfill(37.5, start, end, end, local, hours=13, ratio=2.88)
    assert ledger.total == pytest.approx(37.5) and ledger.stock == pytest.approx(62.5)
    # 14 h on the 25th, 23.5 h on the 26th.
    assert ledger.daily["2026-12-25"] == pytest.approx([13 + 14, 30000 + 14 * HOUR])
    assert ledger.daily["2026-12-26"] == pytest.approx([5 + 23.5, 20000 + 23.5 * HOUR])
    assert ledger.periods["day"] == ("2026-12-26", pytest.approx(28.5))
    assert ledger.periods["month"][1] == pytest.approx(237.5)
    row = ledger.journal[-1]
    assert row["action"] == "bridge_gap" and row["hours"] == 13
    assert row["before"] == 100 and row["after"] == pytest.approx(62.5)
    for kg, s, e in ((0, start, end), (1, end, start), (float("nan"), start, end)):
        with pytest.raises(ValueError):
            ledger.backfill(kg, s, e, end, local)
