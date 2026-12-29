"""CradleLink local push receiver."""
from datetime import timedelta
import json

from aiohttp import web
from homeassistant.components import webhook
from homeassistant.const import Platform
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

DOMAIN = "cradlelink"
PLATFORMS = [Platform.EVENT, Platform.SENSOR, Platform.BINARY_SENSOR]
EVENTS = ("cry", "cry_ended", "test", "lost", "restored", "microphone", "analysis")


def valid(data):
    if not isinstance(data, dict):
        return False
    if data.get("event") in EVENTS:
        return set(data) == {"event"}
    return (
        data.get("event") == "battery"
        and set(data) == {"event", "battery", "charging"}
        and type(data["battery"]) is int and 0 <= data["battery"] <= 100
        and type(data["charging"]) is bool
    )


async def async_setup(hass, config):
    from .speaker import setup
    setup(hass)
    return True


async def async_setup_entry(hass, entry):
    signal = f"{DOMAIN}_{entry.entry_id}"
    hook = entry.data["webhook_id"]
    cancel = None

    @callback
    def expire(_now):
        nonlocal cancel
        cancel = None
        async_dispatcher_send(hass, signal, None, None)

    @callback
    def cleanup():
        if cancel is not None:
            cancel()
        webhook.async_unregister(hass, hook)

    async def receive(_hass, _id, request):
        nonlocal cancel
        if request.content_type != "application/json" or request.content_length is None or request.content_length > 512:
            return web.Response(status=400)
        try:
            data = json.loads(await request.read())
        except (ValueError, RecursionError):
            return web.Response(status=400)
        if not valid(data):
            return web.Response(status=400)
        if data["event"] == "battery":
            if cancel is not None:
                cancel()
            cancel = async_call_later(hass, timedelta(seconds=150), expire)
        async_dispatcher_send(hass, signal, data, dt_util.utcnow())
        return web.Response(status=200)

    webhook.async_register(hass, DOMAIN, entry.title, hook, receive,
                           local_only=entry.data["local_only"], allowed_methods=["POST"])
    entry.async_on_unload(cleanup)
    entry.runtime_data = [*PLATFORMS, Platform.CAMERA] if entry.data.get("media") else PLATFORMS
    await hass.config_entries.async_forward_entry_setups(entry, entry.runtime_data)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, entry.runtime_data)
