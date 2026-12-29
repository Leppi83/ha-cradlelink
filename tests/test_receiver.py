"""Loopback tests. No real device credentials or recordings."""
import asyncio
import io
import unittest

import av
from custom_components.cradlelink.receiver import Pairing, Media, validate, Encoder


class ReceiverTests(unittest.TestCase):
    def test_permissions(self):
        for profile in (5, 6, 7):
            media = Media(profile)
            self.assertEqual(media.audio, profile != 6)
            self.assertEqual(media.video, profile != 5)
        for profile in (1, 2, 3, 4, 8):
            with self.assertRaises(ValueError):
                Media(profile)

    def test_limits(self):
        for kind, size in [(15, 4097), (3, 262145), (13, 1), (12, 32), (1, 1)]:
            with self.assertRaises(ValueError):
                validate(kind, size)

    def test_quality(self):
        from PIL import Image
        for size, fps in [((320, 240), 4), ((640, 480), 8), ((1280, 720), 10)]:
            jpeg = io.BytesIO()
            Image.new("RGB", size).save(jpeg, "JPEG")
            encoder = Encoder(7, jpeg.getvalue())
            self.assertEqual(encoder.fps, fps)
            media = Media(7)
            output = b"".join(encoder.encode(jpeg.getvalue(), media.sample(fps)[1]) for _ in range(fps * 2))
            with av.open(io.BytesIO(output + encoder.finish())) as container:
                video = container.streams.video[0]
                self.assertEqual((video.width, video.height), size)
                self.assertEqual(len(list(container.decode(video=0))), fps * 2)

    def test_transport_stream(self):
        for profile in (5, 6, 7):
            encoder = Encoder(profile)
            output = io.BytesIO()
            for step in range(16):
                output.write(encoder.encode(None, bytes(8000)))
            output.write(encoder.finish())
            output.seek(0)
            with av.open(output) as container:
                self.assertEqual(container.streams.video[0].codec_context.name, 'h264')
                self.assertEqual(len(container.streams.audio), int(profile != 6))
                if profile != 6:
                    self.assertEqual(container.streams.audio[0].codec_context.name, 'aac')
                self.assertGreater(sum(1 for _ in container.decode(video=0)), 10)


class PairingTests(unittest.IsolatedAsyncioTestCase):
    async def test_discovery_hint(self):
        from unittest.mock import AsyncMock, Mock, patch
        from custom_components.cradlelink.receiver import resolve
        for txt, expected in [({}, False), ({b"ha": b"1"}, True), ({b"ha": b"0"}, False)]:
            pairing = Pairing("CL-12ab34cd")
            info = Mock(properties=txt, port=4321, async_request=AsyncMock(return_value=True))
            info.parsed_addresses.return_value = ["192.168.10.5"]
            with patch("custom_components.cradlelink.receiver.AsyncServiceInfo", return_value=info):
                self.assertEqual(await resolve(Mock(), pairing.name, pairing), ("192.168.10.5", 4321))
                self.assertEqual(pairing.assistant, expected)

    async def test_swift(self):
        for assistant in (False, True):
            await self.check_swift(assistant)

    async def check_swift(self, assistant):
        import os
        if not (peer := os.getenv("CRADLE_MEDIA_PEER")):
            self.skipTest("Provide the Swift pairing fixture in CRADLE_MEDIA_PEER")
        proc = await asyncio.create_subprocess_exec(peer, *(["--assistant"] if assistant else []), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        pairing = Pairing("CL-12ab34cd")
        pairing.assistant = assistant
        try:
            async with asyncio.timeout(10):
                code = await pairing.begin(proc.stdout, proc.stdin)
                self.assertEqual(code, (await proc.stdout.readexactly(29)).decode())
                grant = await pairing.confirm()
                self.assertEqual(grant["profile"], 7)
                self.assertEqual(len(grant["pin"]), 130)
                self.assertEqual(await proc.wait(), 0)
        finally:
            pairing.close()
            if proc.returncode is None:
                proc.kill()
                await proc.wait()


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_authenticated_media(self):
        import struct
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from custom_components.cradlelink.receiver import Channel, tls_context, SSL, HEADER

        def record(key, peer):
            return {"key": hex(key.private_numbers().private_value), "pin": peer.public_key().public_bytes(
                serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint).hex()}

        own, peer, other = (ec.generate_private_key(ec.SECP256R1()) for _ in range(3))
        from unittest.mock import patch
        with patch.object(SSL, "TLS_CLIENT_METHOD", SSL.TLS_SERVER_METHOD):
            server_context = tls_context(record(peer, own))
        done = asyncio.Event()
        sampled = asyncio.Event()
        async def handler(reader, writer):
            conn = Channel(server_context, reader, writer)
            conn.tls.set_accept_state()
            try:
                await conn.read_ssl(conn.tls.do_handshake)
                conn.send(1)
                conn.send(6, bytes([1, 3]))
                conn.send(14, b"\x01")
                for _ in range(5):
                    _, _, kind, _, size = HEADER.unpack(await conn.read(12))
                    value = await conn.read(size)
                    if kind == 13 and value == b"\x03":
                        break
                else:
                    return
                # Alternating G.711 µ-law samples, 500 Hz at 16 kHz.
                conn.send(15, (bytes([0x90]) * 16 + bytes([0x10]) * 16) * 125)
                await writer.drain()
                await sampled.wait()
                conn.send(3, b"\xff\xd8\xff\xd9")
                conn.send(25)
                done.set()
                await writer.drain()
            except (SSL.Error, ConnectionError):
                pass
            finally:
                writer.close()
        async with await asyncio.start_server(handler, "127.0.0.1", 0) as listener:
            port = listener.sockets[0].getsockname()[1]
            async with asyncio.timeout(8):
                for pin in (other, peer):
                    reader, writer = await asyncio.open_connection("127.0.0.1", port)
                    try:
                        channel = Channel(tls_context(record(own, pin)), reader, writer)
                        if pin is other:
                            with self.assertRaises(SSL.Error):
                                await channel.read_ssl(channel.tls.do_handshake)
                            continue
                        await channel.read_ssl(channel.tls.do_handshake)
                        media = Media(7)
                        media.viewers = 1
                        async with asyncio.TaskGroup() as tasks:
                            tasks.create_task(media.session(channel, lambda value: None))
                            while len(media.samples) < 8000:
                                await asyncio.sleep(0.01)
                            self.assertGreater(media.last_audio, 0)
                            _, audio = media.sample()
                            sampled.set()
                        self.assertGreater(max(struct.unpack("<4000h", audio)), 1000)
                        encoder = Encoder(7)
                        encoded = b"".join(encoder.encode(None, audio) for _ in range(4)) + encoder.finish()
                        with av.open(io.BytesIO(encoded)) as container:
                            decoded = [frame.to_ndarray() for frame in container.decode(audio=0)]
                            self.assertGreater(max(abs(frame).max() for frame in decoded), 0.05)
                        self.assertTrue(done.is_set() and media.revoked)
                        self.assertIsNone(media.jpeg)
                        self.assertFalse(media.samples)
                    finally:
                        writer.close()

    async def test_mp3(self):
        from custom_components.cradlelink.speaker import MP3
        encoder = MP3()
        data = b"".join(encoder.encode(bytes(8000)) for _ in range(4))
        with av.open(io.BytesIO(data), format="mp3") as stream:
            self.assertGreater(sum(f.samples for f in stream.decode(audio=0)), 8000)
