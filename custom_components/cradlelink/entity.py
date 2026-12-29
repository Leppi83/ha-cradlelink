"""Entities are tied to the entry, never to the secret webhook ID."""
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo, Entity


class CradleEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry, key):
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._signal = f"cradlelink_{entry.entry_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={("cradlelink", entry.entry_id)}, name=entry.title,
            manufacturer="CradleLink", model="iOS",
        )

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, self._signal, self.receive))
