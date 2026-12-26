"""Read-only Home Assistant adapter."""

from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)

import voluptuous as vol

from .coordinator import Manager
from .model import Meter
from .storage import Repository

DOMAIN = "pellet_manager"
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass, config):
    async def adjust(call):
        entry = hass.config_entries.async_get_entry(call.data["config_entry_id"])
        if (
            not entry
            or entry.domain != DOMAIN
            or entry.state is not ConfigEntryState.LOADED
        ):
            raise ServiceValidationError("Pellet Manager entry is not loaded")
        manager = entry.runtime_data
        ledger = manager.meter.ledger
        if call.service == "get_history":
            result = {"transactions": [row.copy() for row in ledger.journal]}
            if manager.suction is not None:
                result["refills"] = [row.copy() for row in manager.suction.intervals]
            return result
        manager.refresh_inputs()
        now = manager.meter.last
        try:
            if call.service == "apply_calibration":
                if manager.model != "auger":
                    raise ServiceValidationError("Calibration requires the auger model")
                ledger.apply(now, manager.capacity)
                manager.refresh_inputs()
            elif call.service == "measure_stock" and manager.model == "auger":
                ledger.measure(
                    call.data["kg"],
                    entry.data["capacity"],
                    now,
                    manager.capacity,
                    manager.settings.get("alpha", 0.15),
                )
            else:
                ledger.adjust(
                    call.service,
                    call.data["kg"],
                    entry.data["capacity"],
                    now,
                    call.data.get("price"),
                )
        except ValueError as exc:
            raise ServiceValidationError(
                "Check quantity, storage capacity or calibration proposal"
            ) from exc
        manager.async_update_listeners()
        await manager.repo.save()

    for action in (
        "set_stock",
        "add_delivery",
        "measure_stock",
        "apply_calibration",
        "get_history",
    ):
        fields = {vol.Required("config_entry_id"): cv.string}
        if action in ("set_stock", "add_delivery", "measure_stock"):
            fields[vol.Required("kg")] = vol.Coerce(float)
        if action == "add_delivery":
            fields[vol.Optional("price")] = vol.Coerce(float)
        hass.services.async_register(
            DOMAIN,
            action,
            adjust,
            schema=vol.Schema(fields),
            supports_response=SupportsResponse.ONLY
            if action == "get_history"
            else SupportsResponse.NONE,
        )
    return True


async def async_setup_entry(hass, entry):
    manager = Manager(hass, entry)
    manager.meter = Meter(await manager.repo.load(entry.data["stock"]))
    entry.runtime_data = manager
    if manager.watch_suction:
        manager.suction = await manager.repo.load_side("suction")
    if manager.runtime_id:
        manager.bridge = await manager.repo.load_side("bridge")
    manager.refresh_inputs()
    entry.async_on_unload(
        async_track_state_change_event(
            hass, list(manager.ids.values()), manager.refresh_inputs
        )
    )
    entry.async_on_unload(
        async_track_time_interval(hass, manager.refresh_inputs, timedelta(seconds=30))
    )
    entry.async_on_unload(entry.add_update_listener(manager.options_changed))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.repo.save()
        return True
    return False


async def async_remove_entry(hass, entry):
    await Repository(hass, entry).remove()
