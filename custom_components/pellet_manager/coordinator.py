"""HA source events and calendar updates."""

import logging
from math import isclose

from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .inputs import MODELS, active_codes, parse_input, primary, sources
from .model import MAX_GAP, seconds
from .storage import Repository
from .suction import TOLERANCE, Limits, is_scheduled, parse_times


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
        self.watch_suction = self.model != "counter" and bool(
            self.settings.get("suction")
        )
        self.runtime_id = (
            self.settings.get("runtime") if self.model != "counter" else None
        )
        self.suction = None
        self.bridge = None
        self.code = None

    def clock(self):
        return dt_util.utcnow().timestamp()

    @property
    def capacity(self):
        return self.meter.ledger.calibrated or self.settings.get("auger", 9.42)

    def read(self, keys, now, gap):
        values = {}
        expires = now + gap
        for key in keys:
            state = self.hass.states.get(self.ids.get(key) or self.settings.get(key))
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
        now = self.clock()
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
        self.track_state(values, ledger.covered - covered)
        if self.suction is not None:
            self.suction.sample(
                now,
                self.suction_code(now),
                self.mark,
                self.limits(),
                self.scheduled,
            )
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
        live = ledger.total - before
        ledger.allocate(live, start or now, now, local, ledger.covered - covered)
        if self.bridge is not None:
            self.run_bridge(now, gap, live, ledger.covered - covered > 0)
        today = local(now)
        self.history = {n: ledger.history(today, n) for n in (7, 30)}
        self.repo.schedule()
        self.async_set_updated_data(meter)

    def track_state(self, values, covered):
        """Charge covered time to the code whose rate Meter.sample just used."""
        if self.suction is not None and covered > 0 and self.code is not None:
            self.suction.account(self.code, covered, active_codes(self.settings))
        self.code = None
        if self.meter.rate is not None and "state" in values:
            try:
                self.code = parse_input(self.settings, "state", values["state"])
            except (KeyError, ValueError, TypeError, OverflowError):
                pass

    def run_bridge(self, now, gap, kg, covered):
        """Book counter-based estimates for gaps once valid data returns."""
        counter = None
        values, quality = {}, "missing"
        if self.settings.get("runtime"):  # gone until the pending reload
            values, _, quality = self.read(["runtime"], now, gap)
        if quality == "ok":
            try:
                raw, unit = values["runtime"]
                counter = seconds(raw, unit.strip() if unit else unit) / 3600
            except (KeyError, ValueError, TypeError, OverflowError):
                pass
        booking = self.bridge.sample(
            now,
            counter,
            self.meter.rate is not None,
            covered,
            kg,
            self.capacity if self.model == "auger" else 1,
            self.bridge_key(),
        )
        if booking:
            self.meter.ledger.backfill(
                booking.kg,
                booking.start,
                booking.end,
                now,
                local,
                hours=booking.hours,
                ratio=booking.ratio,
            )

    def bridge_key(self):
        s = self.settings
        return [
            self.model,
            s.get("active", "4"),
            s.get("inactive"),
            s.get("bitmask", False),
        ]

    def limits(self):
        s = self.settings
        return Limits(
            int(s.get("suction_code", 7)),
            s.get("suction_min", 30),
            s.get("suction_max", 1800),
        )

    def scheduled(self, now):
        stamp = local(now)
        midnight = stamp.replace(hour=0, minute=0, second=0, microsecond=0)
        try:
            times = parse_times(self.settings.get("suction_times", ""))
        except ValueError:
            times = []
        return is_scheduled((stamp - midnight).total_seconds(), times)

    def suction_code(self, now):
        """The state alone, so that feed or pause glitches never hide a refill."""
        values, _, quality = self.read(["state"], now, TOLERANCE)
        if quality != "ok":
            return None
        try:
            return parse_input(self.settings, "state", values["state"])
        except (KeyError, ValueError, TypeError, OverflowError):
            return None

    def fingerprint(self):
        s = self.settings
        return [
            self.capacity,
            self.model,
            s.get("active", "4"),
            s.get("inactive"),
            s.get("bitmask", False),
        ]

    def mark(self):
        ledger, log = self.meter.ledger, self.suction
        return dict(
            time=self.meter.last,
            total=ledger.total,
            covered=ledger.covered,
            active_s=log.active_s,
            startup_s=log.startup_s,
            key=self.fingerprint(),
        )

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
        if self.model != "counter" and (
            bool(settings.get("suction")) != self.watch_suction
            or settings.get("runtime") != self.runtime_id
        ):
            # Suction entities and storage are only set up on a fresh start.
            hass.config_entries.async_schedule_reload(entry.entry_id)
