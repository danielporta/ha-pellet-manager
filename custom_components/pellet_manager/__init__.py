"""Read-only Home Assistant adapter."""

import logging
from datetime import timedelta

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .model import MAX_GAP, Meter, estimate, seconds
from .storage import Repository

DOMAIN = "pellet_manager"
SOURCES = ("state", "feed", "pause")
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


class Manager(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(
            hass, logging.getLogger(__name__), name=DOMAIN, config_entry=entry
        )
        self.repo = Repository(hass, entry)
        self.ids = [entry.data[key] for key in SOURCES]
        self.settings = {**entry.data, **entry.options}

    @callback
    def refresh_inputs(self, event=None):
        now = dt_util.utcnow().timestamp()
        states = [self.hass.states.get(key) for key in self.ids]
        rate, expires = None, now
        if all(states):
            code, *timings = states
            stamps = [s.last_reported.timestamp() for s in states]
            expires = min(stamps) + MAX_GAP
            if max(stamps) <= now and not code.attributes.get("unit_of_measurement"):
                try:
                    values = [
                        seconds(s.state, s.attributes.get("unit_of_measurement"))
                        for s in timings
                    ]
                    rate = estimate(float(code.state), *values, self.settings["auger"])
                except (KeyError, ValueError, OverflowError):
                    pass
        ledger = self.meter.ledger
        before, start = ledger.total, self.meter.last
        self.meter.sample(now, rate, expires)
        ledger.allocate(
            ledger.total - before,
            start or now,
            now,
            lambda t: dt_util.as_local(dt_util.utc_from_timestamp(t)),
        )
        self.repo.schedule()
        self.async_set_updated_data(self.meter)

    async def options_changed(self, hass, entry):
        self.settings = {**entry.data, **entry.options}
        self.refresh_inputs()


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
        manager.refresh_inputs()
        try:
            manager.data.ledger.adjust(
                call.service, call.data["kg"], entry.data["capacity"], manager.data.last
            )
        except ValueError as exc:
            raise ServiceValidationError(
                "Invalid quantity or storage capacity exceeded"
            ) from exc
        manager.async_update_listeners()
        await manager.repo.save()

    for action in ("set_stock", "add_delivery"):
        hass.services.async_register(
            DOMAIN,
            action,
            adjust,
            schema=vol.Schema(
                {
                    vol.Required("config_entry_id"): cv.string,
                    vol.Required("kg"): vol.Coerce(float),
                }
            ),
        )
    return True


async def async_setup_entry(hass, entry):
    manager = Manager(hass, entry)
    manager.meter = Meter(await manager.repo.load(entry.data["stock"]))
    entry.runtime_data = manager
    manager.refresh_inputs()
    entry.async_on_unload(
        async_track_state_change_event(hass, manager.ids, manager.refresh_inputs)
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
    await Repository(hass, entry).store.async_remove()
