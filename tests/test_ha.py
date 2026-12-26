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
    await suction(hass, first, er)
    await bridge(hass, first, er)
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


async def suction(hass, entry, er):
    """Suction from the state code: a top-up and one level-triggered fill."""
    registry = er.async_get(hass)

    def entity(platform, key):
        return registry.async_get_entity_id(
            platform, "pellet_manager", f"{entry.entry_id}_{key}"
        )

    assert entity("binary_sensor", "suction") is None
    options = await hass.config_entries.options.async_init(entry.entry_id)
    for wrong, error in (
        ({"suction_times": "25:00"}, {"suction_times": "invalid_times"}),
        ({"suction_code": 4}, {"suction_code": "suction_active"}),
        ({"suction_min": 600, "suction_max": 600}, {"suction_max": "suction_limits"}),
    ):
        invalid = await hass.config_entries.options.async_configure(
            options["flow_id"], {"suction": True, **wrong}
        )
        assert invalid["errors"] == error
    # The first entry uses the ÖkoFEN bitmask: suction 7 is 128, full burn 16.
    # Fill gaps of the controlled clock below stay within the freshness limit.
    await hass.config_entries.options.async_configure(
        options["flow_id"],
        {"suction": True, "suction_times": "19:00", "freshness": 86400},
    )
    await hass.async_block_till_done()
    manager = entry.runtime_data
    assert manager.suction is not None
    running = entity("binary_sensor", "suction")
    assert running and entity("sensor", "refills")
    hass.states.async_set("sensor.a_state", 16)
    hass.states.async_set("sensor.a_feed", 1, {"unit_of_measurement": "s"})
    hass.states.async_set("sensor.a_pause", 1, {"unit_of_measurement": "s"})
    await hass.async_block_till_done()
    assert manager.meter.rate == pytest.approx(5.12)
    from homeassistant.util import dt as dt_util

    # Start the controlled clock shortly after a local midnight.
    today = dt_util.start_of_local_day(dt_util.now()).timestamp()
    base = today + 86400 if today + 3600 < manager.clock() else today
    base = max(base, manager.clock() + 1)
    now = [base]
    last = [16]
    manager.clock = lambda: now[0]

    def report(state):
        hass.states.async_set("sensor.a_state", state, timestamp=now[0])
        for key in ("feed", "pause"):
            hass.states.async_set(
                f"sensor.a_{key}", 1, {"unit_of_measurement": "s"}, timestamp=now[0]
            )

    async def at(seconds, code=None):
        """Report every 30 s like the source. Unchanged values fire no event,
        so run the 30 s timer refresh by hand."""
        while now[0] < base + seconds - 30:
            now[0] += 30
            report(last[0])
            manager.refresh_inputs()
            await hass.async_block_till_done()
        now[0] = base + seconds
        last[0] = last[0] if code is None else code
        report(last[0])
        manager.refresh_inputs()
        await hass.async_block_till_done()

    async def refill(start, length):
        await at(start, 128)
        await at(start + length // 2, 128)
        await at(start + length, 16)

    await at(30)
    await refill(60, 210)
    assert hass.states.get(running).state == "off"
    # Scheduled top-up at 19:00 local, then a level-triggered fill.
    evening = (
        dt_util.start_of_local_day(
            dt_util.as_local(dt_util.utc_from_timestamp(base))
        ).timestamp()
        + 19 * 3600
        - base
    )
    await at(evening - 600)
    await at(evening + 12, 128)
    assert hass.states.get(running).state == "on"
    await at(evening + 102, 16)
    await refill(evening + 6 * 3600, 240)
    scheduled, level = manager.suction.intervals
    assert scheduled["kind"] == "scheduled" and not scheduled["valid"]
    assert scheduled["run_s"] == 90
    assert level["valid"] and level["run_s"] == 240
    assert level["end"] - level["start"] == pytest.approx(6 * 3600 - 102)
    assert level["kg"] == pytest.approx(5.12 * (6 * 3600 - 102) / 3600)
    assert level["active_s"] == pytest.approx(6 * 3600 - 102)
    assert hass.states.get(entity("sensor", "refills")).state == "3"
    history = await hass.services.async_call(
        "pellet_manager",
        "get_history",
        {"config_entry_id": entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert history["refills"] == [scheduled, level]
    # Diagnostics never touch the stock or the calibration.
    assert manager.meter.ledger.calibrated == pytest.approx(10.24)
    await manager.repo.save()
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert entry.runtime_data.suction.intervals == [scheduled, level]
    assert entry.runtime_data.suction.anchor is None
    # Switching detection off removes its entities.
    options = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        options["flow_id"], {"suction": False}
    )
    await hass.async_block_till_done()
    assert entry.runtime_data.suction is None
    assert entity("binary_sensor", "suction") is None
    assert entity("sensor", "refill_consumption") is None


async def bridge(hass, entry, er):
    """Burner hours bridge a 10 h gap once 20 counter hours are learned."""
    hass.states.async_set("sensor.a_runtime", 8000, {"unit_of_measurement": "kWh"})
    options = await hass.config_entries.options.async_init(entry.entry_id)
    # Never prefilled: bridging is switched on deliberately.
    assert not any(
        str(key) == "runtime" and (key.description or {}).get("suggested_value")
        for key in options["data_schema"].schema
    )
    for wrong, error in (
        ({"runtime": "sensor.a_runtime"}, "invalid_runtime"),
        ({"runtime": "sensor.a_state"}, "duplicate"),
        ({"runtime": "sensor.none"}, "missing_entity"),
    ):
        invalid = await hass.config_entries.options.async_configure(
            options["flow_id"], wrong
        )
        assert invalid["errors"] == {"runtime": error}
    hass.states.async_set("sensor.a_runtime", 8000, {"unit_of_measurement": "h"})
    await hass.config_entries.options.async_configure(
        options["flow_id"], {"runtime": "sensor.a_runtime"}
    )
    await hass.async_block_till_done()
    manager = entry.runtime_data
    assert manager.bridge is not None
    ledger = manager.meter.ledger
    base = manager.clock() + 1
    now = [base]
    manager.clock = lambda: now[0]

    def report(state, hours):
        hass.states.async_set("sensor.a_state", state, timestamp=now[0])
        for key in ("feed", "pause"):
            hass.states.async_set(
                f"sensor.a_{key}", 1, {"unit_of_measurement": "s"}, timestamp=now[0]
            )
        hass.states.async_set(
            "sensor.a_runtime", hours, {"unit_of_measurement": "h"}, timestamp=now[0]
        )
        manager.refresh_inputs()

    # Full burn at 5.12 kg/h, the counter ticks once an hour.
    for step in range(45):
        now[0] = base + step * 1800
        report(16, 8000 + step // 2)
        await hass.async_block_till_done()
    assert manager.bridge.ratio(manager.capacity) == pytest.approx(5.12)
    before = ledger.total
    now[0] += 1800
    report("unavailable", 8022)
    await hass.async_block_till_done()
    now[0] += 10 * 3600
    report(16, 8028)
    await hass.async_block_till_done()
    row = ledger.journal[-1]
    assert row["action"] == "bridge_gap" and row["hours"] == 6
    assert row["kg"] == pytest.approx(6 * 5.12)
    assert ledger.total == pytest.approx(before + 6 * 5.12)
    coverage = er.async_get(hass).async_get_entity_id(
        "sensor", "pellet_manager", f"{entry.entry_id}_coverage"
    )
    attributes = hass.states.get(coverage).attributes
    assert attributes["bridged_kg"] == pytest.approx(30.7)
    assert attributes["learned_counter_hours"] == 22
    await manager.repo.save()
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert entry.runtime_data.bridge.learn_h == 22
    options = await hass.config_entries.options.async_init(entry.entry_id)
    suggested = {
        str(key): (key.description or {}).get("suggested_value")
        for key in options["data_schema"].schema
    }
    assert suggested["runtime"] == "sensor.a_runtime"
    await hass.config_entries.options.async_configure(options["flow_id"], {})
    await hass.async_block_till_done()
    assert "runtime" not in entry.options
    assert entry.runtime_data.bridge is None
