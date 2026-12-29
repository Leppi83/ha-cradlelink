from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import callback
from .entity import CradleEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Charging(entry, "charging")])


class Charging(CradleEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING
    _attr_available = False

    @callback
    def receive(self, data, now):
        if data is None or data["event"] == "battery":
            self._attr_available = data is not None
            self._attr_is_on = data["charging"] if data else None
            self.async_write_ha_state()
