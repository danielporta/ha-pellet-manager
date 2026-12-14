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

    for registry in (
        floor_registry,
        area_registry,
        label_registry,
        device_registry,
        entity_registry,
    ):
        await registry.async_get(hass).async_load()
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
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
        result = await hass.config_entries.flow.async_init(
            "pellet_manager", context={"source": "user"}
        )
        await hass.async_block_till_done()
        flow_id = result["flow_id"]
        invalid = await hass.config_entries.flow.async_configure(
            flow_id, {**data, "confirm": False}
        )
        assert invalid["errors"]["base"] == "stock"
        invalid = await hass.config_entries.flow.async_configure(
            flow_id, {**data, "feed": data["pause"]}
        )
        assert invalid["errors"]["base"] == "sources"
        result = await hass.config_entries.flow.async_configure(flow_id, data)
        await hass.async_block_till_done()
        entry = result["result"]
        assert entry.state.value == "loaded"
        assert entry.runtime_data.data.rate == 5
        entries.append(entry)
    first, second = entries
    assert len(hass.states.async_entity_ids("binary_sensor")) == 4
    assert len(hass.states.async_entity_ids("sensor")) == 28
    hass.states.async_set("sensor.a_feed", "unavailable")
    await hass.async_block_till_done()
    assert first.runtime_data.data.rate is None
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
    detached = second.runtime_data
    for entry in entries:
        assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_set("sensor.b_feed", "unavailable")
    await hass.async_block_till_done()
    assert detached.data.rate == 6
    assert all(
        state.state == "unavailable" for state in hass.states.async_all("binary_sensor")
    )
