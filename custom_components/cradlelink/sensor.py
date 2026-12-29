from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import PERCENTAGE
from homeassistant.core import callback
from .entity import CradleEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Battery(entry, "battery"), LastSeen(entry, "last_seen")])


class Battery(CradleEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_available = False

    @callback
    def receive(self, data, now):
        if data is None or data["event"] == "battery":
            self._attr_available = data is not None
            self._attr_native_value = data["battery"] if data else None
            self.async_write_ha_state()


class LastSeen(CradleEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @callback
    def receive(self, data, now):
        if data:
            self._attr_native_value = now
            self.async_write_ha_state()
