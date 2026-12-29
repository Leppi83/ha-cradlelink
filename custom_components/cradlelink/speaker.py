"""Explicit, time-limited, audio-only playback through a Home Assistant media player."""
import asyncio
from datetime import timedelta
import secrets
import time
import av
from aiohttp import web
import voluptuous as vol

from homeassistant.components.http import HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, service
from homeassistant.helpers.network import get_url


class SpeakerView(HomeAssistantView):
    url = "/api/cradlelink/audio/{ticket}/stream.mp3"
    name = "api:cradlelink:audio"
    requires_auth = True

    def __init__(self):
        self.tickets = {}

    async def get(self, request, ticket):
        pair = self.tickets.get(ticket)
        if not pair or pair[0] < time.monotonic():
            raise web.HTTPNotFound()
        camera = pair[1]
        media = camera.media
        connection = media.channel
        if not connection or not media.live or not media.audio:
            raise web.HTTPServiceUnavailable()
        response = web.StreamResponse(headers={"Content-Type": "audio/mpeg", "Cache-Control": "no-store"})
        if request.method == "HEAD":
            return response
        self.tickets.pop(ticket, None)
        samples = bytearray()
        media.listeners[ticket] = samples
        try:
            media.demand()
            await response.prepare(request)
            encoder = await camera.hass.async_add_executor_job(MP3)
            deadline = time.monotonic()
            while connection is media.channel and media.live:
                chunk = bytes(samples[:8000])
                del samples[:8000]
                data = await camera.hass.async_add_executor_job(encoder.encode, chunk.ljust(8000, b"\0"))
                if data:
                    async with asyncio.timeout(3):
                        await response.write(data)
                deadline = max(deadline + 0.25, time.monotonic())
                await asyncio.sleep(deadline - time.monotonic())
        except (ConnectionError, TimeoutError):
            pass
        finally:
            media.listeners.pop(ticket, None)
            media.demand()
        return response


class MP3:
    def __init__(self):
        self.codec = av.CodecContext.create("libmp3lame", "w")
        self.codec.sample_rate = 16000
        self.codec.layout = "mono"
        self.codec.format = "s16p"
        self.codec.bit_rate = 48000

    def encode(self, pcm):
        audio = av.AudioFrame(format="s16p", layout="mono", samples=4000)
        audio.sample_rate = 16000
        audio.planes[0].update(pcm)
        return b"".join(bytes(packet) for packet in self.codec.encode(audio))


def setup(hass):
    view = SpeakerView()
    hass.http.register_view(view)

    async def play(camera, call):
        if not camera.media.audio or not camera.media.live or not camera.media.channel:
            raise HomeAssistantError("CradleLink live audio is unavailable")
        base = get_url(hass, require_ssl=True, prefer_external=True)
        ticket = secrets.token_urlsafe(32)
        path = view.url.format(ticket=ticket)
        signed = async_sign_path(hass, path, timedelta(seconds=45), use_content_user=True)
        view.tickets[ticket] = (time.monotonic() + 45, camera)
        hass.loop.call_later(46, view.tickets.pop, ticket, None)
        await hass.services.async_call("media_player", "play_media", {
            "entity_id": call.data["player"],
            "media_content_type": "audio/mpeg",
            "media_content_id": base + signed,
        }, blocking=True, context=call.context)

    service.async_register_platform_entity_service(
        hass, "cradlelink", "play_audio", entity_domain="camera", admin_only=True,
        schema={vol.Required("player"): cv.entity_domain("media_player")}, func=play,
    )
