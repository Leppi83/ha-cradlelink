from homeassistant.components.event import EventEntity
from homeassistant.core import callback
from . import EVENTS
from .entity import CradleEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Alarm(entry, "alarm")])


class Alarm(CradleEntity, EventEntity):
    _attr_event_types = list(EVENTS)

    @callback
    def receive(self, data, now):
        if data and data["event"] in EVENTS:
            self._trigger_event(data["event"])
            self.async_write_ha_state()
