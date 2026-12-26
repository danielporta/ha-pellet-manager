from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.components.sensor import SensorStateClass as State
from homeassistant.const import EntityCategory

from .entity import PelletEntity, prune

# Each period is derived from the same cumulative counter.
SENSORS = {
    "quality": (None, None),
    "comparison": ("kg/h", State.MEASUREMENT),
    "calibration": ("kg/h", State.MEASUREMENT),
    "proposal": ("kg/h", State.MEASUREMENT),
    "last_7": ("kg", State.MEASUREMENT),
    "last_30": ("kg", State.MEASUREMENT),
    "average": ("kg/d", State.MEASUREMENT),
    "days": ("d", State.MEASUREMENT),
    "warning_days": ("d", State.MEASUREMENT),
    "rate": ("kg/h", State.MEASUREMENT),
    "total": ("kg", State.TOTAL),
    "stock": ("kg", State.MEASUREMENT),
    "percent": ("%", State.MEASUREMENT),
    "coverage": ("%", State.MEASUREMENT),
    **{key: ("kg", State.TOTAL_INCREASING) for key in ("day", "month", "year")},
    **{key + "_cost": ("EUR", None) for key in ("day", "month", "year")},
}

# Only with suction detection. Diagnostics, they never feed the stock.
SUCTION = {
    "refills": (None, State.TOTAL_INCREASING),
    "refill_consumption": ("kg", State.MEASUREMENT),
}


# Rounded states keep the recorder from storing a row for every 30 s update.
# Calculations and persisted totals stay unrounded.
DIGITS = {
    "comparison": 2,
    "calibration": 3,
    "proposal": 3,
    "last_7": 1,
    "last_30": 1,
    "average": 1,
    "days": 1,
    "warning_days": 1,
    "rate": 2,
    "total": 1,
    "stock": 1,
    "percent": 1,
    "coverage": 1,
    **{key: 1 for key in ("day", "month", "year")},
    **{key + "_cost": 2 for key in ("day", "month", "year")},
    "refill_consumption": 1,
}


async def async_setup_entry(hass, entry, async_add_entities):
    keys = list(SENSORS)
    if entry.runtime_data.model != "auger":
        keys.remove("calibration")
        keys.remove("proposal")
    if (
        entry.runtime_data.model != "auger"
        or "modulation" not in entry.runtime_data.ids
    ):
        keys.remove("comparison")
    if entry.runtime_data.suction is not None:
        keys += list(SUCTION)
    else:
        prune(hass, entry, "sensor", SUCTION)
    async_add_entities(PelletSensor(entry, key) for key in keys)


class PelletSensor(PelletEntity, SensorEntity):
    def __init__(self, entry, key):
        super().__init__(entry, key)
        self._attr_suggested_display_precision = DIGITS.get(key)
        if key == "quality":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = [
                "ok",
                "missing",
                "invalid",
                "stale",
                "reset",
                "baseline",
            ]
        if key in SUCTION:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        self._attr_native_unit_of_measurement, self._attr_state_class = {
            **SENSORS,
            **SUCTION,
        }[key]

    @property
    def native_value(self):
        value = self.raw_value()
        digits = DIGITS.get(self.translation_key)
        if digits is None or value is None:
            return value
        return round(value, digits)

    def raw_value(self):
        key = self.translation_key
        meter = self.coordinator.data
        data = meter.ledger
        settings = self.coordinator.settings
        if key == "quality":
            return meter.quality
        if key == "refills":
            return self.coordinator.suction.count
        if key == "refill_consumption":
            return self.refill_summary()["median"]
        if key == "comparison":
            return meter.comparison
        if key == "calibration":
            return self.coordinator.capacity
        if key == "proposal":
            return data.proposal
        if key in ("last_7", "last_30"):
            return self.coordinator.history[int(key.split("_")[1])][0]
        if key in ("average", "days", "warning_days"):
            total = self.coordinator.history[7][0]
            if key == "average":
                return total / 7 if total is not None else None
            if not total or meter.quality != "ok":
                return None
            remaining = (
                data.stock
                if key == "days"
                else max(0, data.stock - settings["threshold"])
            )
            return remaining * 7 / total
        if key == "rate":
            return meter.rate
        if key == "coverage":
            return 100 * data.covered / data.observed if data.observed else None
        if key == "percent":
            return 100 * data.stock / settings["capacity"]
        if key in ("stock", "total"):
            return getattr(data, key)
        kg = data.periods[key.removesuffix("_cost")][1]
        if key.endswith("_cost"):
            price = settings.get("price")
            return kg * price / 1000 if price else None
        return kg

    def refill_summary(self):
        return self.coordinator.suction.summary(
            self.coordinator.settings.get("hopper") or None
        )

    @property
    def extra_state_attributes(self):
        if self.translation_key == "refills":
            return {"last_run": self.coordinator.suction.last_run}
        if self.translation_key == "refill_consumption":
            summary = self.refill_summary()
            summary.pop("median")
            return summary
        if self.translation_key == "coverage" and self.coordinator.bridge:
            bridge = self.coordinator.bridge
            scale = (
                self.coordinator.capacity if self.coordinator.model == "auger" else 1
            )
            return {
                "bridged_kg": round(bridge.booked_kg, 1),
                "bridged_hours": round(bridge.booked_s / 3600, 1),
                "bridge_ratio": bridge.ratio(scale),
                "learned_counter_hours": bridge.learn_h,
                "rejected_bridges": bridge.rejected,
            }
        if self.translation_key == "quality":
            return {
                "valid_days_7": self.coordinator.history[7][1],
                "valid_days_30": self.coordinator.history[30][1],
            }
        if self.translation_key == "stock":
            return {"last_transaction": self.coordinator.data.ledger.transaction}
        return None
