from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import callback
from .entity import CradleEntity, MediaMetric


async def async_setup_entry(hass, entry, async_add_entities):
    entities = [Charging(entry, "charging")]
    if media := entry.data.get("media"):
        entities.append(Connection(entry, "connected"))
        if media["profile"] in (5, 7):
            entities.extend([Indicator(entry, "microphone"), Indicator(entry, "audio_stream")])
    async_add_entities(entities)


class Indicator(MediaMetric, BinarySensorEntity):
    @property
    def is_on(self):
        return self._value


class Connection(Indicator):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY


class Charging(CradleEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING
    _attr_available = False

    @callback
    def receive(self, data, now):
        if data is None or data["event"] == "battery":
            self._attr_available = data is not None
            self._attr_is_on = data["charging"] if data else None
            self.async_write_ha_state()
