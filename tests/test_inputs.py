"""Synthetic readings and time series only."""

import pytest
from custom_components.pellet_manager.config_flow import suggested_sources
from custom_components.pellet_manager.inputs import (
    inactive_codes,
    level_rates,
    modulation,
    primary,
    state_code,
)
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


@pytest.mark.parametrize(
    "raw,mask,expected",
    [
        ("4", False, 5),
        ("4", True, 0),
        ("16", True, 5),
        ("32", True, 0),
        ("268435472", True, 5),
        (" Nachlauf ", False, 0),
        ("LEISTUNGSBRAND", False, 5),
        ("Zündung", False, 0),
        ("Störung", False, 0),
        ("Aus", False, 0),
    ],
)
def test_state_encoding(raw, mask, expected):
    config = dict(auger=10, bitmask=mask)
    assert (
        primary(config, dict(state=(raw, None), feed=(1, "s"), pause=(1, "s")))
        == expected
    )


@pytest.mark.parametrize(
    "raw,code",
    [
        ("Zuendung", 2),
        ("Pelletwarnung", 9),
        ("Pelletswarnung", 9),
        ("Pell Switch", 10),
        ("Pell-Switch", 10),
        ("STOERUNG", 11),
        ("Leistungs brand", 4),
    ],
)
def test_state_spelling(raw, code):
    assert state_code({}, raw) == code


@pytest.mark.parametrize(
    "raw,mask",
    [
        ("Leistungsbrand Störung", False),
        ("16", False),
        ("nicht aktiv", False),
        (0, True),
        (48, True),
        (2048 + 16, True),
        (2**28, True),
    ],
)
def test_ambiguous_state(raw, mask):
    with pytest.raises(ValueError):
        primary(
            dict(auger=10, bitmask=mask),
            dict(state=(raw, None), feed=(1, "s"), pause=(1, "s")),
        )


def test_inactive_codes():
    values = dict(state=("99", None), feed=(0, "s"), pause=(0, "s"))
    assert primary(dict(auger=10), values) == 0
    assert inactive_codes(dict(active="4,99")) == set()
    with pytest.raises(ValueError):
        primary(dict(auger=10, inactive=""), values)
    assert primary(dict(auger=10, inactive="99"), values) == 0
    assert primary(dict(auger=10, inactive=" 99, 100 "), values) == 0
    assert primary(dict(auger=10, inactive="99", bitmask=True), values) == 0
    for inactive in ("4", "x", "-1", "99,"):
        with pytest.raises(ValueError):
            primary(dict(auger=10, inactive=inactive), values)


def test_suggested_sources():
    class States:
        def __init__(self, ids):
            self.ids = ids

        def async_entity_ids(self, domain):
            return self.ids

    class Hass:
        def __init__(self, ids):
            self.states = States(ids)

    one = [
        "sensor.boiler_pellematic_1_l_state",
        "sensor.boiler_pellematic_1_l_statetext",
        "sensor.boiler_pellematic_1_l_runtimeburner",
        "sensor.boiler_pellematic_1_l_resttimeburner",
        "sensor.boiler_pellematic_1_l_modulation",
    ]
    assert suggested_sources(Hass(one), "auger") == {
        "state": one[0],
        "feed": one[2],
        "pause": one[3],
    }
    assert suggested_sources(Hass(one), "modulation") == {
        "state": one[0],
        "modulation": one[4],
    }
    # Two boilers: no guess for the ambiguous state.
    two = one + ["sensor.boiler_pellematic_2_l_state"]
    assert "state" not in suggested_sources(Hass(two), "auger")
    assert suggested_sources(Hass(one), "counter") == {}
