"""HA camera. One authenticated sender connection shared by HA's stream worker."""
import asyncio
import contextlib
from datetime import timedelta
import io
import secrets
import time

from aiohttp import web
from OpenSSL import SSL
from homeassistant.components import zeroconf
from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from PIL import Image

from .rtc import Dashboard
from .receiver import Channel, Encoder, Media, resolve, tls_context


def jpeg_dimensions(data):
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG"]) as image:
            if max(image.size) <= 1280 and min(image.size) <= 720:
                return f"{image.width} × {image.height}"
    except (OSError, ValueError, Image.DecompressionBombError):
        pass
    return None


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([CradleCamera(entry)])


class CradleCamera(Camera):
    _attr_has_entity_name = True
    _attr_translation_key = "live"
    _attr_should_poll = False
    _attr_supported_features = CameraEntityFeature.STREAM
    _attr_available = False

    def __init__(self, entry):
        super().__init__()
        self.entry = entry
        self.record = entry.data["media"]
        self.media = Media(self.record["profile"])
        self.dashboard = Dashboard(self.media)
        self._attr_unique_id = entry.entry_id + "_live"
        self._attr_device_info = DeviceInfo(identifiers={("cradlelink", entry.entry_id)})
        self._configured_stream = None
        self.runner = None
        self.source = None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        # The random loopback path is only for HA's local AV worker. HA handles
        # dashboard authorization and the expiring playback URLs sent to Cast.
        path = "/" + secrets.token_hex(32) + ".ts"
        app = web.Application()
        app.router.add_get(path, self.serve, allow_head=False)
        self.runner = web.AppRunner(app, access_log=None, shutdown_timeout=2)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await site.start()
        self.source = f"http://127.0.0.1:{self.runner.addresses[0][1]}{path}"
        self.async_on_remove(async_track_time_interval(
            self.hass, self.update_metrics, timedelta(seconds=1)
        ))
        self.worker = self.entry.async_create_background_task(
            self.hass, self.connect(), "CradleLink media receiver"
        )

    async def update_metrics(self, _now):
        media = self.media
        jpeg = media.jpeg
        resolution = None
        if jpeg and media.live and media.ready and time.monotonic() - media.last_frame < 2:
            resolution = await self.hass.async_add_executor_job(jpeg_dimensions, jpeg)
        now = time.monotonic()
        connected = media.channel is not None and not media.revoked
        live = connected and media.live
        mic = live and media.audio and bool(media.last_input) and now - media.last_input < 2
        audio = live and media.audio and bool(media.last_audio) and now - media.last_audio < 2
        async_dispatcher_send(self.hass, f"cradlelink_{self.entry.entry_id}_media", {
            "connected": connected,
            "microphone": mic if live and media.audio else None,
            "audio_stream": audio if live and media.audio else None,
            "level": media.level if mic else None,
            "resolution": resolution if live and media.ready and media.jpeg else None,
        })

    async def async_will_remove_from_hass(self):
        self.worker.cancel()
        await asyncio.gather(self.worker, return_exceptions=True)
        await self.dashboard.shutdown()
        if self.runner:
            await self.runner.cleanup()
        await super().async_will_remove_from_hass()

    async def async_handle_async_webrtc_offer(self, offer_sdp, session_id, send_message):
        await self.dashboard.offer(offer_sdp, session_id, send_message)

    async def async_on_webrtc_candidate(self, session_id, candidate):
        await self.dashboard.candidate(session_id, candidate)

    def close_webrtc_session(self, session_id):
        self.dashboard.close(session_id)

    async def async_create_stream(self):
        """Keep Cast close to live without changing other HA cameras."""
        stream = await super().async_create_stream()
        if stream is None or stream is self._configured_stream:
            return stream

        # CradleLink emits a keyframe every second at all three frame rates.
        # HA copies settings per stream. Never mutate a shared HA default.
        settings = getattr(stream.add_provider("hls"), "stream_settings", None)
        defaults = self.hass.data.get("stream", {}).get("settings")
        if settings is not None and defaults is not None and settings is not defaults:
            settings.min_segment_duration = 0.9
            if settings.ll_hls:
                settings.part_target_duration = 0.5
                settings.hls_advance_part_limit = 6
                settings.hls_part_timeout = 1.0
            else:
                settings.part_target_duration = 1.0
        # The local MPEG-TS source always starts with a keyframe and known
        # H.264 / optional AAC tracks. Avoid probing several seconds of video.
        stream.pyav_options.update(analyzeduration="400000", fpsprobesize="2")
        self._configured_stream = stream
        return stream

    async def stream_source(self):
        return self.source

    async def async_camera_image(self, width=None, height=None):
        if self.media.live and time.monotonic() - self.media.last_frame < 2:
            return self.media.jpeg
        return None

    def status(self, live):
        if not live:
            for session_id in list(self.dashboard.sessions):
                self.dashboard.close(session_id)
        if self._attr_available != live:
            self._attr_available = live
            self.async_write_ha_state()

    async def connect(self):
        azc = await zeroconf.async_get_async_instance(self.hass)
        while not self.media.revoked:
            writer = None
            try:
                async with asyncio.timeout(12):
                    address = await resolve(azc, self.record["sender"])
                    context = await self.hass.async_add_executor_job(tls_context, self.record)
                    reader, writer = await asyncio.open_connection(*address)
                    channel = Channel(context, reader, writer)
                    await channel.read_ssl(channel.tls.do_handshake)
                await self.media.session(channel, self.status)
            except (OSError, ValueError, asyncio.IncompleteReadError, SSL.Error):
                pass
            finally:
                self.media.reset()
                self.status(False)
                await self.dashboard.shutdown()
                if writer:
                    writer.close()
            if self.media.revoked:
                self.hass.config_entries.async_update_entry(
                    self.entry, data={**self.entry.data, "media": None}
                )
                self.hass.config_entries.async_schedule_reload(self.entry.entry_id)
                return
            await asyncio.sleep(4)

    async def serve(self, request):
        media = self.media
        if media.viewers or not media.live or not media.channel:
            raise web.HTTPServiceUnavailable()
        connection = media.channel
        response = web.StreamResponse(headers={"Content-Type": "video/mp2t", "Cache-Control": "no-store"})
        media.viewers += 1
        encoder = None
        try:
            media.demand()
            await response.prepare(request)
            # Probe a fresh JPEG before fixing the stream dimensions. Audio-only
            # and camera-off sessions must still start without waiting for video.
            until = time.monotonic() + 1.5
            while (media.video and media.ready and media.jpeg is None and media.live
                   and media.channel is connection and time.monotonic() < until):
                await asyncio.sleep(0.025)
            encoder = await self.hass.async_add_executor_job(Encoder, self.record["profile"], media.jpeg)
            deadline = time.monotonic()
            while media.live and media.channel is connection:
                block = await self.hass.async_add_executor_job(encoder.encode, *media.sample(encoder.fps))
                if block:
                    async with asyncio.timeout(3):
                        await response.write(block)
                deadline = max(deadline + 1 / encoder.fps, time.monotonic())
                await asyncio.sleep(deadline - time.monotonic())
        except (ConnectionError, TimeoutError, SSL.Error):
            pass
        finally:
            media.viewers -= 1
            with contextlib.suppress(ConnectionError, SSL.Error):
                media.demand()
            if encoder:
                await self.hass.async_add_executor_job(encoder.finish)
        return response
