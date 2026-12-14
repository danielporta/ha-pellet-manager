from dataclasses import asdict

import pytest

from custom_components.pellet_manager.model import Ledger, Meter, estimate, seconds


def test_rate():
    assert estimate(4, seconds(7726, "ms"), seconds(8, "s"), 9.42) == pytest.approx(
        4.628, abs=0.002
    )
    assert estimate(4, 0, 0, 10) is None
    assert estimate(5, 0, 0, 10) == 0
    assert estimate(0, 1, 1, 10) == 0
    assert estimate(13, 1, 1, 10) is None
    for value in ("nan", "-1", "unavailable", "inf"):
        with pytest.raises(ValueError):
            seconds(value, "s")


def test_boundaries_and_calibration():
    meter = Meter(Ledger(5))
    for t, rate in [(0, 12), (300, 24), (450, 0), (600, 0)]:
        meter.sample(t, rate, t + 300)
    assert meter.ledger.total == 2
    assert meter.ledger.stock == 3
    assert meter.ledger.covered == 600


def test_gaps_and_restart():
    meter = Meter(Ledger(20))
    for t, rate in [(0, 12), (10, None), (20, 12), (41, 12), (400, 12)]:
        meter.sample(t, rate, t + 20)
    assert meter.ledger.covered == 0
    assert meter.ledger.observed == 400
    meter.sample(410, 12, 430)
    restored = Meter(Ledger(**asdict(meter.ledger)))
    restored.sample(420, 12, 440)
    assert restored.ledger == meter.ledger


def test_transactions():
    data = Ledger(10)
    data.adjust("add_delivery", 5, 15, 1)
    assert data.stock == 15
    for kg in (1, -1, 0, float("nan")):
        with pytest.raises(ValueError):
            data.adjust("add_delivery", kg, 15, 2)
    data.adjust("set_stock", 0, 15, 3)
    assert data.stock == data.total == 0
    assert data.transaction["before"] == 15


def test_local_calendar():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("Europe/Berlin")

    def local(t):
        return datetime.fromtimestamp(t, tz)

    midnight = datetime(2026, 1, 1, tzinfo=tz).timestamp()
    ledger = Ledger(10)
    ledger.allocate(2, midnight - 90, midnight - 30, local)
    ledger.allocate(3, midnight - 30, midnight + 60, local)
    for _, kg in ledger.periods.values():
        assert kg == 2
    ledger.allocate(1, midnight + 60, midnight + 90, local)
    assert ledger.periods["day"] == ("2026-01-01", 3)


def test_expired_input_cannot_be_bridged():
    meter = Meter(Ledger(5))
    meter.sample(0, 10, 10)
    meter.sample(11, 10, 10)
    assert meter.rate is None
    meter.sample(12, 10, 312)
    assert meter.ledger.total == 0
