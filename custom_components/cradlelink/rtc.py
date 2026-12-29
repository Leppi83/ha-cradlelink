"""Receive-only dashboard playback. HA authorizes signaling for the camera."""
import asyncio
import contextlib
from fractions import Fraction
import io
import time

import av
from aiortc import MediaStreamTrack, RTCConfiguration, RTCPeerConnection, RTCSessionDescription
from aiortc.mediastreams import MediaStreamError
from aiortc.sdp import candidate_from_sdp
from homeassistant.components.camera import WebRTCAnswer, WebRTCError
from OpenSSL import SSL
from PIL import Image


def video_frame(jpeg):
    if jpeg:
        with Image.open(io.BytesIO(jpeg), formats=["JPEG"]) as image:
            if max(image.size) > 1280 or min(image.size) > 720:
                raise ValueError("Invalid image dimensions")
            return av.VideoFrame.from_image(image.convert("RGB"))
    return av.VideoFrame.from_image(Image.new("RGB", (320, 240)))


class LiveTrack(MediaStreamTrack):
    """Use only the latest image and a short, independent audio queue."""

    def __init__(self, media, kind):
        super().__init__()
        self.kind = kind
        self.media = media
        self.channel = media.channel
        self.buffer = bytearray()
        self.started = None
        self.deadline = 0
        self.pts = 0
        self.last_image = None

    def stop(self):
        self.last_image = None
        if self.readyState == "live" and self.started is not None:
            if self.kind == "audio":
                self.media.listeners.pop(self, None)
                self.buffer.clear()
            else:
                self.media.rtc_viewers -= 1
            with contextlib.suppress(ConnectionError, SSL.Error):
                self.media.demand()
        super().stop()

    def check_live(self):
        if (self.readyState != "live" or not self.media.live or self.media.revoked
                or self.media.channel is not self.channel):
            self.stop()
            raise MediaStreamError

    async def recv(self):
        self.check_live()
        if self.started is None:
            self.started = self.deadline = time.monotonic()
            if self.kind == "audio":
                self.media.listeners[self] = self.buffer
            else:
                self.media.rtc_viewers += 1
            self.media.demand()
        if self.kind == "audio":
            await asyncio.sleep(max(0, self.deadline - time.monotonic()))
            self.check_live()
            self.deadline = max(self.deadline + .02, time.monotonic())
            # 20 ms of signed 16-bit mono at 16 kHz. Discard old sound on stalls.
            if len(self.buffer) > 8000:
                del self.buffer[:-5120]
            block = bytes(self.buffer[:640])
            del self.buffer[:640]
            frame = av.AudioFrame(format="s16", layout="mono", samples=320)
            frame.planes[0].update(block.ljust(640, b"\0"))
            frame.sample_rate = 16000
            frame.time_base = Fraction(1, 16000)
            frame.pts = self.pts
            self.pts += 320
            return frame

        while True:
            self.check_live()
            now = time.monotonic()
            jpeg = self.media.jpeg if self.media.ready and now - self.media.last_frame < 2 else None
            if jpeg is not self.last_image or now >= self.deadline:
                break
            await asyncio.sleep(.015)
        self.last_image = jpeg
        self.deadline = now + .25
        frame = await asyncio.to_thread(video_frame, jpeg)
        self.check_live()
        if jpeg and not self.media.ready:
            frame = await asyncio.to_thread(video_frame, None)
        frame.time_base = Fraction(1, 90000)
        frame.pts = max(self.pts, round((now - self.started) * 90000))
        self.pts = frame.pts + 1
        return frame


class Dashboard:
    def __init__(self, media):
        self.media = media
        self.sessions = {}
        self.closing = set()

    def close(self, session_id):
        if not (session := self.sessions.pop(session_id, None)):
            return
        peer, timer, tracks = session
        timer.cancel()
        for track in tracks:
            track.stop()
        task = asyncio.create_task(peer.close())
        self.closing.add(task)
        task.add_done_callback(self.closing.discard)

    async def shutdown(self):
        for session_id in list(self.sessions):
            self.close(session_id)
        if self.closing:
            await asyncio.gather(*self.closing, return_exceptions=True)

    async def offer(self, sdp, session_id, send):
        if (not self.media.live or not self.media.channel or self.media.revoked
                or len(self.sessions) >= 4 or session_id in self.sessions):
            send(WebRTCError("webrtc_unavailable", "Live stream unavailable"))
            return
        peer = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        timer = asyncio.get_running_loop().call_later(20, self.close, session_id)
        tracks = []
        self.sessions[session_id] = (peer, timer, tracks)

        @peer.on("connectionstatechange")
        def changed():
            if peer.connectionState == "connected":
                timer.cancel()
            elif peer.connectionState in ("failed", "closed"):
                self.close(session_id)

        try:
            async with asyncio.timeout(12):
                await peer.setRemoteDescription(RTCSessionDescription(sdp, "offer"))
                enabled = set()
                for transceiver in peer.getTransceivers():
                    kind = transceiver.kind
                    transceiver.direction = "inactive"
                    if kind in enabled or not getattr(self.media, kind, False):
                        continue
                    track = LiveTrack(self.media, kind)
                    transceiver.sender.replaceTrack(track)
                    transceiver.direction = "sendonly"
                    tracks.append(track)
                    enabled.add(kind)
                if not tracks:
                    raise ValueError("No compatible media")
                await peer.setLocalDescription(await peer.createAnswer())
                if session_id in self.sessions:
                    send(WebRTCAnswer(peer.localDescription.sdp))
        except asyncio.CancelledError:
            self.close(session_id)
            raise
        except Exception:
            self.close(session_id)
            send(WebRTCError("webrtc_offer_failed", "Unable to start CradleLink playback"))

    async def candidate(self, session_id, value):
        if not (session := self.sessions.get(session_id)):
            return
        peer = session[0]
        if not value.candidate:
            await peer.addIceCandidate(None)
            return
        try:
            candidate = candidate_from_sdp(value.candidate.removeprefix("candidate:"))
            candidate.sdpMid = value.sdp_mid
            candidate.sdpMLineIndex = value.sdp_m_line_index
            await peer.addIceCandidate(candidate)
        except (ValueError, AssertionError, IndexError):
            return
