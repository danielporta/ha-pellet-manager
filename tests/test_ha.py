import asyncio
from pathlib import Path

import pytest
from homeassistant import config_entries, loader, setup
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError


def test_entries(tmp_path):
    (tmp_path / "custom_components").symlink_to(Path("custom_components").resolve())
    asyncio.run(run(tmp_path))


async def run(path):
    hass = HomeAssistant(str(path))
    loader.async_setup(hass)
    from homeassistant.helpers import (
        area_registry,
        device_registry,
        entity_registry,
        floor_registry,
        label_registry,
    )

    if hasattr(device_registry, "async_setup"):
        from homeassistant.helpers import frame, entity, translation

        frame.async_setup(hass)
        entity.async_setup(hass)
        translation.async_setup(hass)
        device_registry.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    for registry in (
        floor_registry,
        area_registry,
        label_registry,
        device_registry,
        entity_registry,
    ):
        await registry.async_get(hass).async_load()
    await setup.async_setup_component(hass, "persistent_notification", {})
    entries = []
    for prefix in ("a", "b"):
        data = dict(
            name=prefix,
            capacity=100,
            stock=10,
            threshold=5,
            confirm=True,
            auger=10,
            price=300,
        )
        for key, value in (("state", 4), ("feed", 1), ("pause", 1)):
            data[key] = f"sensor.{prefix}_{key}"
            hass.states.async_set(
                data[key], value, {} if key == "state" else {"unit_of_measurement": "s"}
            )
        if prefix == "b":
            data["modulation"] = "sensor.b_modulation"
            hass.states.async_set(data["modulation"], 50, {"unit_of_measurement": "%"})
        result = await hass.config_entries.flow.async_init(
            "pellet_manager", context={"source": "user"}
        )
        await hass.async_block_till_done()
        flow_id = result["flow_id"]
        await hass.config_entries.flow.async_configure(flow_id, {"model": "auger"})
        invalid = await hass.config_entries.flow.async_configure(
            flow_id, {**data, "confirm": False}
        )
        assert invalid["errors"]["base"] == "stock"
        invalid = await hass.config_entries.flow.async_configure(
            flow_id, {**data, "feed": data["pause"]}
        )
        assert invalid["errors"] == {"feed": "duplicate", "pause": "duplicate"}
        invalid = await hass.config_entries.flow.async_configure(
            flow_id, {**data, "active": "Leistungsbrand"}
        )
        assert invalid["errors"] == {"active": "invalid_codes"}
        hass.states.async_set(data["feed"], 0, {"unit_of_measurement": "kg"})
        invalid = await hass.config_entries.flow.async_configure(flow_id, data)
        assert invalid["errors"] == {"feed": "duration_unit"}
        hass.states.async_set(data["feed"], 0, {"unit_of_measurement": "s"})
        hass.states.async_set(data["pause"], 0, {"unit_of_measurement": "s"})
        if prefix == "b":
            hass.states.async_set(data["modulation"], "unavailable")
            hass.states.async_set(data["state"], "Nachlauf")
        else:
            hass.states.async_set(data["state"], 16)
            invalid = await hass.config_entries.flow.async_configure(flow_id, data)
            assert invalid["errors"] == {"state": "invalid_state"}
            data["bitmask"] = True
        result = await hass.config_entries.flow.async_configure(flow_id, data)
        await hass.async_block_till_done()
        entry = result["result"]
        assert entry.state.value == "loaded"
        meter = entry.runtime_data.data
        if prefix == "a":
            assert meter.rate is None and meter.quality == "invalid"
        else:
            assert meter.rate == 0 and meter.quality == "ok"
            assert meter.comparison is None
            hass.states.async_set(data["modulation"], 50, {"unit_of_measurement": "%"})
        assert meter.ledger.total == 0
        hass.states.async_set(data["feed"], 1, {"unit_of_measurement": "s"})
        hass.states.async_set(data["pause"], 1, {"unit_of_measurement": "s"})
        hass.states.async_set(data["state"], 16 if prefix == "a" else "Leistungsbrand")
        await hass.async_block_till_done()
        assert meter.rate == 5
        entries.append(entry)
    first, second = entries
    assert len(hass.states.async_entity_ids("binary_sensor")) == 4
    assert len(hass.states.async_entity_ids("sensor")) == 46
    assert second.runtime_data.data.comparison == pytest.approx(2.314815)
    hass.states.async_set("sensor.b_state", 4)
    hass.states.async_set("sensor.b_modulation", "unknown")
    await hass.async_block_till_done()
    assert second.runtime_data.data.comparison is None
    assert second.runtime_data.data.quality == "ok"
    hass.states.async_set("sensor.a_feed", 3, {"unit_of_measurement": "s"})
    await hass.async_block_till_done()
    assert first.runtime_data.data.rate == 7.5
    hass.states.async_set("sensor.a_pause", 3000, {"unit_of_measurement": "ms"})
    await hass.async_block_till_done()
    assert first.runtime_data.data.rate == 5
    hass.states.async_set("sensor.a_feed", "unavailable")
    await hass.async_block_till_done()
    assert first.runtime_data.data.rate is None
    assert first.runtime_data.data.quality == "missing"
    assert second.runtime_data.data.rate == 5
    options = await hass.config_entries.options.async_init(second.entry_id)
    await hass.config_entries.options.async_configure(
        options["flow_id"], {"auger": 12, "price": 400}
    )
    await hass.async_block_till_done()
    assert second.runtime_data.data.rate == 6
    from homeassistant.helpers import entity_registry as er

    def read(key):
        entity_id = er.async_get(hass).async_get_entity_id(
            "sensor", "pellet_manager", f"{second.entry_id}_{key}"
        )
        return float(hass.states.get(entity_id).state)

    assert read("rate") == 6
    # States are rounded for the recorder; the ledger keeps full precision.
    ledger_b = second.runtime_data.data.ledger
    ledger_b.total += 0.123456
    second.runtime_data.async_update_listeners()
    await hass.async_block_till_done()
    assert read("total") == round(ledger_b.total, 1) != ledger_b.total
    assert read("day_cost") == pytest.approx(read("day") * 0.4)
    payload = dict(config_entry_id=first.entry_id, kg=42)
    await hass.services.async_call(
        "pellet_manager", "set_stock", payload, blocking=True
    )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "pellet_manager", "add_delivery", {**payload, "kg": 60}, blocking=True
        )
    assert await hass.config_entries.async_reload(first.entry_id)
    assert first.runtime_data.data.ledger.stock == 42
    assert second.runtime_data.data.ledger.stock <= 10
    await hass.services.async_call(
        "pellet_manager",
        "add_delivery",
        {**payload, "kg": 10, "price": 300},
        blocking=True,
    )
    journal = await hass.services.async_call(
        "pellet_manager",
        "get_history",
        {"config_entry_id": first.entry_id},
        blocking=True,
        return_response=True,
    )
    assert journal["transactions"][-1]["after"] == 52
    assert journal["transactions"][-1]["price"] == 300
    await hass.services.async_call(
        "pellet_manager", "measure_stock", payload, blocking=True
    )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "pellet_manager",
            "apply_calibration",
            {"config_entry_id": first.entry_id},
            blocking=True,
        )
    # Simulate a completed, well-covered measurement window on the first entry.
    ledger = first.runtime_data.data.ledger
    ledger.reference["time"] -= 90000
    ledger.reference["stock"] = 100
    ledger.covered += 90000
    ledger.observed += 90000
    ledger.total += 50
    await hass.services.async_call(
        "pellet_manager", "measure_stock", payload, blocking=True
    )
    assert ledger.proposal == pytest.approx(10.24)
    await hass.services.async_call(
        "pellet_manager",
        "apply_calibration",
        {"config_entry_id": first.entry_id},
        blocking=True,
    )
    assert await hass.config_entries.async_reload(first.entry_id)
    assert first.runtime_data.capacity == pytest.approx(10.24)
    assert first.runtime_data.data.ledger.total == ledger.total
    # Options show the calibrated rate and keep it unless it is edited.
    options = await hass.config_entries.options.async_init(first.entry_id)
    assert options["data_schema"]({})["auger"] == pytest.approx(10.24)
    invalid = await hass.config_entries.options.async_configure(
        options["flow_id"], {"threshold": 101}
    )
    assert invalid["errors"] == {"threshold": "threshold"}
    await hass.config_entries.options.async_configure(
        options["flow_id"], {"threshold": 50, "price": 100}
    )
    await hass.async_block_till_done()
    assert first.runtime_data.data.ledger.calibrated == pytest.approx(10.24)
    assert first.runtime_data.settings["threshold"] == 50
    low = er.async_get(hass).async_get_entity_id(
        "binary_sensor", "pellet_manager", f"{first.entry_id}_low"
    )
    assert hass.states.get(low).state == "on"
    # A confirmed off code such as 99 counts as zero instead of a gap.
    hass.states.async_set("sensor.a_feed", 0, {"unit_of_measurement": "s"})
    hass.states.async_set("sensor.a_pause", 0, {"unit_of_measurement": "s"})
    hass.states.async_set("sensor.a_state", 99)
    await hass.async_block_till_done()
    assert first.runtime_data.data.quality == "ok"
    options = await hass.config_entries.options.async_init(first.entry_id)
    await hass.config_entries.options.async_configure(
        options["flow_id"], {"inactive": ""}
    )
    await hass.async_block_till_done()
    assert first.runtime_data.data.quality == "invalid"
    options = await hass.config_entries.options.async_init(first.entry_id)
    invalid = await hass.config_entries.options.async_configure(
        options["flow_id"], {"inactive": "4"}
    )
    assert invalid["errors"] == {"inactive": "invalid_inactive"}
    await hass.config_entries.options.async_configure(
        options["flow_id"], {"inactive": "99"}
    )
    await hass.async_block_till_done()
    assert first.runtime_data.data.quality == "ok"
    assert first.runtime_data.data.rate == 0
    assert first.runtime_data.data.ledger.calibrated == pytest.approx(10.24)
    for model, value, unit in (
        ("modulation", 50, "%"),
        ("levels", 3, None),
        ("counter", 100, "kg"),
    ):
        key = "level" if model == "levels" else model
        source = "sensor.test_" + key
        hass.states.async_set(
            source, value, {"unit_of_measurement": unit} if unit else {}
        )
        flow = await hass.config_entries.flow.async_init(
            "pellet_manager", context={"source": "user"}
        )
        await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"model": model}
        )
        user_data = dict(
            name=model, stock=100, capacity=6000, threshold=400, confirm=True
        )
        user_data[key] = source
        if model != "counter":
            user_data["state"] = "sensor.b_state"
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], user_data
        )
        await hass.async_block_till_done()
        extra = result["result"]
        entries.append(extra)
        assert extra.state.value == "loaded"
        if model == "counter":
            hass.states.async_set(source, 102, {"unit_of_measurement": "kg"})
            await hass.async_block_till_done()
            assert extra.runtime_data.data.ledger.stock == 98
        else:
            assert extra.runtime_data.data.rate == pytest.approx(
                1.08 if model == "levels" else 2.314815
            )
        await hass.services.async_call(
            "pellet_manager",
            "measure_stock",
            {"config_entry_id": extra.entry_id, "kg": 50},
            blocking=True,
        )
        assert extra.runtime_data.data.ledger.stock == 50
        assert extra.runtime_data.data.ledger.transaction["action"] == "measure_stock"
    detached = second.runtime_data
    for entry in entries:
        assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_set("sensor.b_feed", "unavailable")
    await hass.async_block_till_done()
    assert detached.data.rate == 6
    assert all(
        state.state == "unavailable" for state in hass.states.async_all("binary_sensor")
    )
