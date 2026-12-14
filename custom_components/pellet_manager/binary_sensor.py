from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)

from .entity import PelletEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(PelletAlert(entry, key) for key in ("low", "invalid"))


class PelletAlert(PelletEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self):
        if self.translation_key == "invalid":
            return self.coordinator.data.quality != "ok"
        return (
            self.coordinator.data.ledger.stock <= self.coordinator.settings["threshold"]
        )
