from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import PERCENTAGE
from homeassistant.core import callback
from .entity import CradleEntity, MediaMetric


async def async_setup_entry(hass, entry, async_add_entities):
    entities = [Battery(entry, "battery"), LastSeen(entry, "last_seen")]
    if media := entry.data.get("media"):
        if media["profile"] in (5, 7):
            entities.append(Level(entry, "level"))
        if media["profile"] in (6, 7):
            entities.append(Reading(entry, "resolution"))
    async_add_entities(entities)


class Reading(MediaMetric, SensorEntity):
    @property
    def native_value(self):
        return self._value


class Level(Reading):
    _attr_native_unit_of_measurement = "dBFS"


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
