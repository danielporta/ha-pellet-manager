from homeassistant.components.sensor import SensorEntity
from homeassistant.components.sensor import SensorStateClass as State

from .entity import PelletEntity

# Each period is derived from the same cumulative counter.
SENSORS = {
    "rate": ("kg/h", State.MEASUREMENT),
    "total": ("kg", State.TOTAL),
    "stock": ("kg", State.MEASUREMENT),
    "percent": ("%", State.MEASUREMENT),
    "coverage": ("%", State.MEASUREMENT),
    **{key: ("kg", State.TOTAL_INCREASING) for key in ("day", "month", "year")},
    **{key + "_cost": ("EUR", None) for key in ("day", "month", "year")},
}


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(PelletSensor(entry, key) for key in SENSORS)


class PelletSensor(PelletEntity, SensorEntity):
    _attr_suggested_display_precision = 2

    def __init__(self, entry, key):
        super().__init__(entry, key)
        self._attr_native_unit_of_measurement, self._attr_state_class = SENSORS[key]

    @property
    def native_value(self):
        key = self.translation_key
        meter = self.coordinator.data
        data = meter.ledger
        settings = self.coordinator.settings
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

    @property
    def extra_state_attributes(self):
        if self.translation_key == "stock":
            return {"last_transaction": self.coordinator.data.ledger.transaction}
        return None
