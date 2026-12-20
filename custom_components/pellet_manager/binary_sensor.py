from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory

from .entity import PelletEntity, prune


async def async_setup_entry(hass, entry, async_add_entities):
    entities = [PelletAlert(entry, key) for key in ("low", "invalid")]
    if entry.runtime_data.suction is not None:
        entities.append(PelletSuction(entry, "suction"))
    else:
        prune(hass, entry, "binary_sensor", ["suction"])
    async_add_entities(entities)


class PelletAlert(PelletEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self):
        if self.translation_key == "invalid":
            return self.coordinator.data.quality != "ok"
        return (
            self.coordinator.data.ledger.stock <= self.coordinator.settings["threshold"]
        )


class PelletSuction(PelletEntity, BinarySensorEntity):
    """Boiler reports suction (state code 7 by default)."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self):
        return self.coordinator.suction.running
