from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from dataclasses import asdict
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
