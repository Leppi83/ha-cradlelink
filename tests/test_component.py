"""Run against Home Assistant Core in a disposable configuration directory."""
import asyncio
import os
from pathlib import Path
import tempfile
import shutil
import json
from unittest.mock import patch
from aiohttp.test_utils import make_mocked_request
from homeassistant import auth, bootstrap, loader, config_entries
from homeassistant.core import HomeAssistant
from homeassistant.components import webhook
from homeassistant.setup import async_setup_component

async def run(root):
    hass = HomeAssistant(root)
    hass.config.skip_pip = True
    loader.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    await loader.async_get_custom_components(hass)
    await bootstrap.async_load_base_functionality(hass)
    hass.auth = await auth.auth_manager_from_config(hass, [], [])
    try:
        assert await async_setup_component(hass, "webhook", {"http": {"server_host": ["127.0.0.1"]}})
        flow = hass.config_entries.flow
        form = await flow.async_init("cradlelink", context={"source": "user"})
        assert form["step_id"] == "user"
        result = await flow.async_configure(form["flow_id"], {"name": "Nursery", "local_only": True})
        hook = result["description_placeholders"]["webhook_id"]
        assert len(hook) == 64
        result = await flow.async_configure(result["flow_id"], {})
        entry = result["result"]
        await hass.async_block_till_done()
        assert entry.state.value == "loaded", entry.state
        from custom_components.cradlelink.config_flow import CradleLinkFlow
        probe = CradleLinkFlow()
        probe.hass = hass
        with patch("homeassistant.components.zeroconf.async_get_async_instance"), \
             patch("custom_components.cradlelink.receiver.resolve", return_value=("192.168.10.2", 1234)), \
             patch("asyncio.open_connection", side_effect=TimeoutError("secret")), \
             patch("custom_components.cradlelink.config_flow._LOGGER.warning") as warning:
            failed = await probe.async_step_sender({"sender": "CL-12345678"})
            assert failed["reason"] == "pair_failed"
            assert warning.call_args.args[1:] == ("tcp_connect", "TimeoutError")
        from unittest.mock import AsyncMock, Mock
        from custom_components.cradlelink.receiver import MediaProfileRequired, PairingDeclined
        for error, reason in [(MediaProfileRequired(), "pair_profile"),
                              (PairingDeclined(), "pair_declined"),
                              (TimeoutError(), "pair_timeout"),
                              (asyncio.IncompleteReadError(b"", 1), "pair_closed"),
                              (ValueError("secret"), "pair_invalid")]:
            probe._pairing = Mock(confirm=AsyncMock(side_effect=error))
            with patch("custom_components.cradlelink.config_flow._LOGGER.warning") as warning:
                failed = await probe.async_step_compare({"matches": True})
                assert failed["reason"] == reason, failed["reason"]
                assert "secret" not in str(warning.call_args)
                probe._pairing.close.assert_called_once()
        async def send(payload):
            body = json.dumps(payload).encode()
            request = make_mocked_request("POST", "/test", app=hass.http.app, headers={"Content-Type": "application/json", "Content-Length": str(len(body))})
            request._read_bytes = body
            request._cache["remote"] = "127.0.0.1"
            return await webhook.async_handle_webhook(hass, hook, request)
        assert (await send({"event": "test"})).status == 200
        await send({"event": "cry"})
        with patch("custom_components.cradlelink.async_call_later") as schedule:
            await send({"event": "battery", "battery": 62, "charging": True})
            assert schedule.call_args.args[1].total_seconds() == 150
            expire = schedule.call_args.args[2]
        assert (await send({"event": "battery", "battery": 110, "charging": False})).status == 400
        assert (await send({"event": "invalid"})).status == 400
        states = hass.states.async_all()
        assert any(s.attributes.get("event_type") == "cry" for s in states), states
        assert (await send({"event": "cry_ended"})).status == 200
        assert any(s.attributes.get("event_type") == "cry_ended" for s in hass.states.async_all())
        assert (await send({"event": "cry_ended", "extra": 1})).status == 400
        assert any(s.state == "62" for s in states)
        assert any(s.domain == "binary_sensor" and s.state == "on" for s in states)
        assert all(hook not in str(s) for s in states)
        expire(None)
        await hass.async_block_till_done()
        assert sum(s.state == "unavailable" for s in hass.states.async_all()
                   if s.domain in {"binary_sensor", "sensor"}) == 2
        second = await flow.async_init("cradlelink", context={"source": "user"})
        second = await flow.async_configure(second["flow_id"], {"name": "Room 2", "local_only": True})
        assert second["description_placeholders"]["webhook_id"] != hook
        other = (await flow.async_configure(second["flow_id"], {}))["result"]
        await hass.async_block_till_done()
        await send({"event": "battery", "battery": 47, "charging": False})
        assert sum(s.state == "47" for s in hass.states.async_all()) == 1
        await hass.config_entries.async_remove(other.entry_id)
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert (await send({"event": "restored"})).status == 200
        from homeassistant.components import camera
        from custom_components.cradlelink.camera import CradleCamera
        from unittest.mock import Mock
        size = None
        async def fake_connect(self):
            nonlocal size
            import io
            from PIL import Image
            sample = io.BytesIO()
            size = {"eco": (320, 240), "standard": (640, 480), "hd": (1280, 720)}[os.getenv("CRADLE_QUALITY", "hd")]
            Image.new("RGB", size).save(sample, "JPEG")
            self.media.jpeg = sample.getvalue()
            self.media.channel = Mock()
            self.media.live = self.media.ready = True
            self.status(True)
            await asyncio.Event().wait()

        with patch.object(CradleCamera, "connect", fake_connect):
            hass.config_entries.async_update_entry(entry, data={**entry.data, "media": {"profile": 7}})
            assert await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()
            entity_id, = hass.states.async_entity_ids("camera")
            import time
            from dataclasses import asdict
            global_stream_settings = asdict(hass.data["stream"]["settings"])
            started = time.monotonic()
            url = await camera.async_request_stream(hass, entity_id, "hls")
            assert url.startswith("/api/hls/")
            entity = camera.get_camera_from_entity_id(hass, entity_id)
            from homeassistant.helpers import entity_registry as er
            registry = er.async_get(hass)
            def metric(domain, key):
                uid = f"{entry.entry_id}_{key}"
                return hass.states.get(registry.async_get_entity_id(domain, "cradlelink", uid)).state
            entity.media.last_frame = time.monotonic()
            entity.media.note_level(16384, audio=False)
            await entity.update_metrics(None)
            assert metric("binary_sensor", "connected") == "on"
            assert metric("binary_sensor", "microphone") == "on"
            assert metric("binary_sensor", "audio_stream") == "off"
            assert metric("sensor", "level") == "-6"
            assert metric("sensor", "resolution") == f"{size[0]} × {size[1]}"
            entity.media.note_level(0, audio=True)
            await entity.update_metrics(None)
            assert metric("binary_sensor", "audio_stream") == "on"
            assert metric("sensor", "level") == "-96"
            entity.media.last_input -= 3
            entity.media.last_audio -= 3
            await entity.update_metrics(None)
            assert metric("binary_sensor", "microphone") == "off"
            assert metric("sensor", "level") == "unavailable"
            async with asyncio.timeout(20):
                while not list(entity.stream.add_provider("hls").get_segments()):
                    await asyncio.sleep(0.25)
            assert entity.media.viewers == 1
            assert entity.stream.available
            assert list(entity.stream.add_provider("hls").get_segments()), "no HLS segments"
            import re
            from homeassistant.components.stream.hls import HlsMasterPlaylistView
            track = entity.stream.add_provider("hls")
            async with asyncio.timeout(12):
                while len(track.sequences) < 2:
                    await asyncio.sleep(0.25)
            from homeassistant.components.stream.hls import HlsPlaylistView
            print("First playable playlist after", round(time.monotonic() - started, 2), "s", flush=True)
            async with asyncio.timeout(16):
                while sum(segment.complete for segment in track.get_segments()) < 2:
                    await asyncio.sleep(.05)
            media_playlist = HlsPlaylistView.render(track)
            print(media_playlist[:750], flush=True)
            durations = [float(t) for t in re.findall(r"#EXTINF:([0-9.]+)", media_playlist)]
            assert len(durations) >= 2 and all(.85 <= d <= 1.15 for d in durations), durations
            assert "#EXT-X-TARGETDURATION:1\n" in media_playlist
            assert asdict(hass.data["stream"]["settings"]) == global_stream_settings
            if global_stream_settings["ll_hls"]:
                assert "PART-TARGET=0.500" in media_playlist
                assert "PART-HOLD-BACK=1.000" in media_playlist
            playlist = HlsMasterPlaylistView.render(track)
            print(playlist, flush=True)
            assert re.search(r'CODECS="avc1\.[0-9a-fA-F]{6},mp4a\.40\.2"', playlist), playlist
            calls = []
            async def capture(call):
                calls.append(call.data)
            hass.services.async_register("media_player", "play_media", capture)
            from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription
            from homeassistant.components.camera.const import StreamType
            from webrtc_models import RTCIceCandidateInit
            assert StreamType.WEB_RTC in entity.camera_capabilities.frontend_stream_types
            client = RTCPeerConnection(RTCConfiguration(iceServers=[]))
            client.addTransceiver("video", direction="recvonly")
            messages = []
            with patch("aioice.ice.get_host_addresses", return_value=["127.0.0.1"]):
                await client.setLocalDescription(await client.createOffer())
                lines = client.localDescription.sdp.splitlines()
                offer = "\r\n".join(line for line in lines if not line.startswith(("a=candidate:", "a=end-of-candidates"))) + "\r\n"
                await entity.async_handle_async_webrtc_offer(offer, "browser", messages.append)
                for line in lines:
                    if line.startswith("a=candidate:"):
                        candidate = RTCIceCandidateInit(candidate=line[2:], sdp_mid="0", sdp_m_line_index=0)
                        await entity.async_on_webrtc_candidate("browser", candidate)
                await client.setRemoteDescription(RTCSessionDescription(messages[0].answer, "answer"))
            async with asyncio.timeout(6):
                await client.getReceivers()[0].track.recv()
            assert entity.media.rtc_viewers == 1
            with patch("homeassistant.components.camera.services.get_url", return_value="https://ha.example.org"):
                await hass.services.async_call("camera", "play_stream", {
                    "entity_id": entity_id, "media_player": "media_player.hub", "format": "hls"
                }, blocking=True)
            assert calls.pop()["media_content_id"] == "https://ha.example.org" + url
            assert entity.media.viewers == 1
            entity.close_webrtc_session("browser")
            await client.close()
            assert not entity.media.rtc_viewers and entity.media.viewers == 1
            assert entity.media.requested == 3
            print("PASS simultaneous dashboard WebRTC and HLS Cast action")
            with patch("custom_components.cradlelink.speaker.get_url", return_value="https://ha.example.org"):
                await hass.services.async_call("cradlelink", "play_audio", {
                    "entity_id": entity_id, "player": "media_player.test"
                }, blocking=True)
            assert calls[0]["media_content_id"].startswith("https://ha.example.org/api/cradlelink/audio/")
            assert "authSig=" in calls[0]["media_content_id"]
            await entity.stream.stop()
            entity.media.reset()
            await entity.update_metrics(None)
            assert metric("binary_sensor", "connected") == "off"
            assert metric("binary_sensor", "microphone") == "unavailable"
            await hass.config_entries.async_remove(entry.entry_id)
            print("PASS HA camera and HLS")

        print("PASS config flow, events, battery, validation, unload and reload")
    finally:
        await hass.async_stop(force=True)

with tempfile.TemporaryDirectory() as root:
    shutil.copytree(Path(__file__).resolve().parents[1] / "custom_components", Path(root) / "custom_components")
    asyncio.run(run(root))
