"""Local encrypted WebRTC playback, without external ICE servers."""
import asyncio
import io
import time
import unittest
from unittest.mock import Mock, patch

from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription
from PIL import Image

from custom_components.cradlelink.receiver import Media
from custom_components.cradlelink.rtc import Dashboard


class DashboardTests(unittest.IsolatedAsyncioTestCase):
    @patch("aioice.ice.get_host_addresses", return_value=["127.0.0.1"])
    async def test_playback(self, _addresses):
        for profile in (5, 6, 7):
            async with asyncio.timeout(12):
                await self.play(profile)

    async def play(self, profile):
        media = Media(profile)
        media.channel = Mock()
        media.live = media.ready = True
        dashboard = Dashboard(media)
        client = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        client.addTransceiver("audio", direction="recvonly")
        client.addTransceiver("video", direction="recvonly")
        messages = []
        try:
            await client.setLocalDescription(await client.createOffer())
            await dashboard.offer(client.localDescription.sdp, "test", messages.append)
            await client.setRemoteDescription(RTCSessionDescription(messages[0].answer, "answer"))
            while media.requested != {5: 1, 6: 2, 7: 3}[profile]:
                await asyncio.sleep(.01)
            self.assertEqual(media.requested, {5: 1, 6: 2, 7: 3}[profile])
            self.assertEqual(media.viewers, 0)
            image = io.BytesIO()
            Image.new("RGB", (640, 480), "red").save(image, "JPEG")
            media.jpeg = image.getvalue()
            media.last_frame = time.monotonic()
            for buf in media.listeners.values():
                buf.extend((b"\x00\x30" * 16 + b"\x00\xd0" * 16) * 200)
            tracks = {t.kind: t.receiver.track for t in client.getTransceivers() if t.receiver.track}
            if media.audio:
                for _ in range(12):
                    frame = await tracks["audio"].recv()
                    if max(abs(x) for x in memoryview(frame.planes[0]).cast("h")) > 1000:
                        break
                else:
                    self.fail("Audio was silent")
            if media.video:
                for _ in range(8):
                    frame = await tracks["video"].recv()
                    if frame.width == 640 and frame.to_image().getpixel((30, 30))[0] > 200:
                        break
                else:
                    self.fail("Live image missing")
            await dashboard.shutdown()
            self.assertFalse(media.listeners)
            self.assertEqual(media.requested, 0)
        finally:
            await client.close()
            await dashboard.shutdown()

    async def test_stop_and_revoke(self):
        from aiortc.mediastreams import MediaStreamError
        from custom_components.cradlelink.rtc import LiveTrack
        media = Media(7)
        media.live = media.ready = True
        media.channel = Mock()
        video = LiveTrack(media, "video")
        audio = LiveTrack(media, "audio")
        image = io.BytesIO()
        Image.new("RGB", (320, 240), "red").save(image, "JPEG")
        media.jpeg, media.last_frame = image.getvalue(), time.monotonic()
        self.assertGreater((await video.recv()).to_image().getpixel((5, 5))[0], 200)
        await audio.recv()
        media.ready = False
        media.demand()
        self.assertEqual(media.requested, 1)
        self.assertEqual((await video.recv()).to_image().getpixel((5, 5)), (0, 0, 0))
        media.revoked = True
        for track in (video, audio):
            with self.assertRaises(MediaStreamError):
                await track.recv()
        self.assertFalse(media.listeners)
        self.assertEqual(media.rtc_viewers, 0)

    async def test_invalid_offer(self):
        media = Media(7)
        media.channel = Mock()
        media.live = True
        dashboard = Dashboard(media)
        messages = []
        await dashboard.offer("invalid", "bad", messages.append)
        self.assertEqual(messages[0].code, "webrtc_offer_failed")
        self.assertFalse(dashboard.sessions)
        await dashboard.shutdown()
