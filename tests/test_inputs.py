"""Synthetic readings and time series only."""

import pytest
from custom_components.pellet_manager.inputs import primary, modulation, level_rates
from custom_components.pellet_manager.model import Ledger, Meter


@pytest.mark.parametrize("scale", [0.001, 0.01])
def test_scaling_independent_of_comparison(scale):
    values = dict(
        state=("4", None),
        feed=(7726 * scale, "s"),
        pause=(8000 * scale, "s"),
        modulation=(50, "%"),
    )
    assert primary({"auger": 9.42}, values) == pytest.approx(4.628, abs=0.002)
    assert primary({"model": "modulation"}, values) == pytest.approx(2.314815)
    assert modulation({}, (100, "%")) == pytest.approx(4.62963)


@pytest.mark.parametrize("value,unit", [(101, "%"), (-1, "%"), ("nan", "%"), (10, "s")])
def test_modulation_validation(value, unit):
    with pytest.raises(ValueError):
        modulation({}, (value, unit))


def test_levels_and_unknown_state():
    config = {"model": "levels", "active": "3,4", "rates": "1=2,2.5=3.1"}
    assert primary(config, dict(state=(3, None), level=(2.5, None))) == 3.1
    with pytest.raises(KeyError):
        primary(config, dict(state=(4, None), level=(2, None)))
    with pytest.raises(ValueError):
        primary(config, dict(state=(17, None), level=(1, None)))
    with pytest.raises(ValueError):
        level_rates({"rates": "1=0,1=1"})


def test_native_reset_gaps_and_restart():
    m = Meter(Ledger(6000))
    for t, v in [
        (0, 5000),
        (30, 5001),
        (60, 1),
        (90, 2),
        (120, None),
        (150, 10),
        (500, 20),
        (530, 21),
    ]:
        m.native(t, v, t + 300, 300)
    assert m.ledger.total == 3
    assert m.ledger.stock == 5997
    assert m.ledger.covered == 90
    m = Meter(m.ledger)
    m.native(560, 100, 860, 300)
    assert m.ledger.total == 3
    assert primary({"model": "counter"}, {"counter": (0.05, "t")}) == 50


def test_season():
    m = Meter(Ledger(6000))
    # Half an hour at 4 kg/h every two hours, 180 days.
    for t in range(0, 180 * 86400 + 1, 300):
        m.sample(t, 4 if t % 7200 < 1800 else 0, t + 300)
    assert m.ledger.total == pytest.approx(4320)
    assert m.ledger.stock == pytest.approx(1680)
    assert m.ledger.covered == 180 * 86400
