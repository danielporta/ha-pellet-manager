from dataclasses import asdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.pellet_manager.model import Ledger


@pytest.mark.parametrize("covered, expected", [(86400, 10.15), (80000, None)])
def test_calibration(covered, expected):
    data = Ledger(100)
    data.measure(100, 6000, 0, 10, 0.15)
    data.adjust("add_delivery", 1000, 6000, 100, 320)
    data = Ledger(**asdict(data))
    data.total = 100
    data.covered = covered
    data.measure(990, 6000, 86400, 10, 0.15)
    assert data.proposal == pytest.approx(expected)
    assert data.journal[1]["price"] == 320
    if expected:
        data.apply(86401, 10)
        assert data.calibrated == pytest.approx(expected)
    with pytest.raises(ValueError):
        data.apply(86402, 10)
    assert data.total == 100


@pytest.mark.parametrize("month,day", [(3, 30), (10, 26)])
def test_calendar_forecast(month, day):
    tz = ZoneInfo("Europe/Berlin")
    today = datetime(2026, month, day, tzinfo=tz)
    data = Ledger(100)
    for i in range(1, 31):
        start = today - timedelta(days=i)
        duration = (start + timedelta(days=1)).timestamp() - start.timestamp()
        data.daily[start.date().isoformat()] = [10, duration]
    assert data.history(today, 30) == (300, 30)
    data.daily.pop((today - timedelta(days=2)).date().isoformat())
    assert data.history(today, 7) == (None, 6)


def test_migrate_v01():
    from custom_components.pellet_manager.storage import restore

    data = restore(
        dict(stock=14, total=65, covered=72, observed=90, transaction={"kg": 14}), 6000
    )
    assert data.journal == [{"kg": 14}]
    assert data.total == 65
    assert data.reference == {}
    assert data.daily == {}


@pytest.mark.parametrize(
    "record",
    [
        {},
        {"stock": 7000},
        {"total": float("nan")},
        {"journal": "oops"},
        {"covered": 100},
        {"reference": {"time": 10}},
    ],
)
def test_bad_storage(record):
    from homeassistant.exceptions import HomeAssistantError
    from custom_components.pellet_manager.storage import restore

    with pytest.raises(HomeAssistantError):
        restore(
            {**dict(stock=14, total=65, covered=72, observed=90), **record}
            if record
            else {},
            6000,
        )


def test_forecast_window_across_midnight():
    zone = ZoneInfo("Europe/Berlin")

    def local(value):
        return datetime.fromtimestamp(value, zone)

    data = Ledger(100)
    today = datetime(2026, 1, 1, tzinfo=zone).timestamp()
    for start in range(int(today) - 7 * 86400 - 30, int(today), 300):
        data.allocate(0.01, start, start + 300, local, 300)
    amount, days = data.history(local(today), 7)
    assert days == 7
    assert amount == pytest.approx(20.16)
    assert data.periods["year"][1] == pytest.approx(0.009)


@pytest.mark.parametrize(
    "duration,estimate,end", [(86400, 49, 60), (86400, 100, 80), (86399, 60, 40)]
)
def test_calibration_rejects_small_samples_or_outliers(duration, estimate, end):
    data = Ledger(100)
    data.measure(100, 6000, 0, 10, 0.15)
    data.total = estimate
    data.covered = duration
    data.measure(end, 6000, duration, 10, 0.15)
    assert data.proposal is None
    assert data.stock == end
