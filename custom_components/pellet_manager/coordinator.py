"""HA source events and calendar updates."""

import logging
from math import isclose

from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .inputs import MODELS, active_codes, parse_input, primary, sources
from .model import MAX_GAP
from .storage import Repository


def local(timestamp):
    return dt_util.as_local(dt_util.utc_from_timestamp(timestamp))


class Manager(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(
            hass, logging.getLogger(__name__), name=entry.domain, config_entry=entry
        )
        self.repo = Repository(hass, entry)
        self.settings = {**entry.data, **entry.options}
        self.model = self.settings.get("model", "auger")
        self.ids = {key: entry.data[key] for key in sources(self.settings)}
        self.history = {}

    @property
    def capacity(self):
        return self.meter.ledger.calibrated or self.settings.get("auger", 9.42)

    def read(self, keys, now, gap):
        values = {}
        expires = now + gap
        for key in keys:
            state = self.hass.states.get(self.ids[key])
            if not state or state.state in ("unknown", "unavailable"):
                return {}, now, "missing"
            stamp = state.last_reported.timestamp()
            expires = min(expires, stamp + gap)
            if stamp > now or expires < now:
                return {}, expires, "stale"
            values[key] = (state.state, state.attributes.get("unit_of_measurement"))
        return values, expires, "ok"

    @callback
    def refresh_inputs(self, event=None):
        now = dt_util.utcnow().timestamp()
        gap = self.settings.get("freshness", MAX_GAP)
        meter = self.meter
        ledger = meter.ledger
        before, start, covered = ledger.total, meter.last, ledger.covered
        values, expires, meter.quality = self.read(MODELS[self.model], now, gap)
        reading = None
        if values:
            try:
                reading = primary({**self.settings, "auger": self.capacity}, values)
            except (KeyError, ValueError, TypeError, OverflowError):
                pass
            if reading is None:
                meter.quality = "invalid"
        if self.model == "counter":
            meter.native(now, reading, expires, gap)
        else:
            meter.sample(now, reading, expires, gap)
        meter.comparison = None
        if self.model == "auger" and "modulation" in self.ids and reading is not None:
            extra, _, _ = self.read(["modulation"], now, gap)
            if extra:
                try:
                    rate = parse_input(self.settings, "modulation", extra["modulation"])
                    meter.comparison = (
                        rate
                        if parse_input(self.settings, "state", values["state"])
                        in active_codes(self.settings)
                        else 0
                    )
                except (ValueError, TypeError):
                    pass
        ledger.allocate(
            ledger.total - before, start or now, now, local, ledger.covered - covered
        )
        today = local(now)
        self.history = {n: ledger.history(today, n) for n in (7, 30)}
        self.repo.schedule()
        self.async_set_updated_data(meter)

    async def options_changed(self, hass, entry):
        settings = {**entry.data, **entry.options}
        ledger = self.meter.ledger
        # The options form shows the rate in use, so an unchanged value keeps
        # an applied calibration and only a real edit replaces it.
        manual = self.model == "auger" and not isclose(
            settings.get("auger", 9.42), self.capacity, rel_tol=1e-6
        )
        if manual:
            ledger.calibrated = None
            ledger.record(
                "manual_calibration",
                dt_util.utcnow().timestamp(),
                after=settings["auger"],
            )
        if manual or any(
            settings.get(k, d) != self.settings.get(k, d)
            for k, d in (("active", "4"), ("bitmask", False))
        ):
            ledger.reference = {}
            ledger.proposal = None
        self.settings = settings
        self.refresh_inputs()
        await self.repo.save()
