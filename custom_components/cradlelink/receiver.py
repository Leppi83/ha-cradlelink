"""Authenticated CradleLink v2 receiver. No PSK fallback and no camera controls."""
import asyncio
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import hashlib
import io
import ipaddress
import math
import re
import struct
import time

import av
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils, x25519
from OpenSSL import SSL
from PIL import Image, ImageOps
from pyhpke import AEADId, CipherSuite, KDFId, KEMId, KEMKey
from zeroconf import IPVersion
from zeroconf.asyncio import AsyncServiceInfo

SUITE = CipherSuite.new(KEMId.DHKEM_X25519_HKDF_SHA256, KDFId.HKDF_SHA256, AEADId.CHACHA20_POLY1305)
HEADER = struct.Struct(">2sBBII")
SIGN = ec.ECDSA(hashes.SHA256())
CURVE = ec.SECP256R1()


async def resolve(azc, name, pairing=None):
    if not re.fullmatch(r"CL-[0-9a-f]{8}", name):
        raise ValueError("Invalid service label")
    kind = "_cradlepair._tcp.local." if pairing else "_cradlelive._tcp.local."
    info = AsyncServiceInfo(kind, name + "." + kind)
    if not await info.async_request(azc.zeroconf, 4000):
        raise ConnectionError
    if pairing is not None:
        pairing.assistant = info.properties.get(b"ha") == b"1"
    for value in info.parsed_addresses(IPVersion.V4Only):
        address = ipaddress.ip_address(value)
        if address.is_private and not (address.is_loopback or address.is_unspecified or address.is_multicast):
            return value, info.port
    raise ConnectionError


class MediaProfileRequired(ValueError):
    """The sender granted a non-media role."""


class PairingDeclined(ValueError):
    """The sender declined the request."""


class Pairing:
    def __init__(self, name):
        self.name = name
        self.assistant = False
        self.key = ec.generate_private_key(CURVE)
        self.ephemeral = x25519.X25519PrivateKey.generate()
        self.writer = None
        self.timer = None

    def close(self):
        if self.timer:
            self.timer.cancel()
        if self.writer:
            self.writer.close()

    async def begin(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.timer = asyncio.get_running_loop().call_later(60, self.close)
        own = self.ephemeral.public_key().public_bytes_raw()
        writer.write((b"\x26" if self.assistant else b"\x21") + own)
        challenge = await reader.readexactly(33)
        if challenge[0] != 0x22 or challenge[1:] == own:
            raise ValueError
        self.peer = KEMKey.from_pyca_cryptography_key(x25519.X25519PublicKey.from_public_bytes(challenge[1:]))
        self.secret = KEMKey.from_pyca_cryptography_key(self.ephemeral)
        label = self.name.encode()
        self.transcript = (b"CradleLink/WLAN-pairing/_cradlepair._tcp/local." +
                           bytes((3 if self.assistant else 2, len(label))) + label + own + challenge[1:])
        return hashlib.sha256(self.transcript).digest()[:12].hex("-", 2).upper()

    async def confirm(self):
        if self.writer.is_closing():
            raise TimeoutError
        point = self.key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        info = self.transcript + b"\x01"
        sig = utils.decode_dss_signature(self.key.sign(info + point, SIGN))
        enc, sender = SUITE.create_sender_context(self.peer, info, sks=self.secret)
        self.writer.write(b"\x23" + enc + sender.seal(b"\x01" + point + b"".join(v.to_bytes(32) for v in sig)))
        tag = await self.reader.readexactly(1)
        if tag == b"\x15":
            raise PairingDeclined
        if tag == b"\x24":
            raise MediaProfileRequired
        if tag != b"\x25":
            raise ValueError
        data = await self.reader.readexactly(210)
        info = self.transcript + b"\x02"
        plain = SUITE.create_recipient_context(data[:32], self.secret, info, pks=self.peer).open(data[32:])
        pin = plain[33:98]
        if len(plain) != 162 or pin == point or await self.reader.read(1):
            raise ValueError
        verifier = ec.EllipticCurvePublicKey.from_encoded_point(CURVE, pin)
        signature = utils.encode_dss_signature(int.from_bytes(plain[-64:-32]), int.from_bytes(plain[-32:]))
        verifier.verify(signature, info + pin, SIGN)
        if plain[32] not in (5, 6, 7):
            raise MediaProfileRequired
        return {"sender": self.name, "profile": plain[32], "pin": pin.hex(),
                "key": self.key.private_numbers().private_value.to_bytes(32).hex()}


def tls_context(record):
    identity = ec.derive_private_key(int(record["key"], 16), CURVE)
    issuer = ec.EllipticCurvePublicKey.from_encoded_point(CURVE, bytes.fromhex(record["pin"]))
    session = ec.generate_private_key(CURVE)
    now = datetime.now(timezone.utc)
    def name(value):
        return x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, value)])
    cert = (x509.CertificateBuilder().issuer_name(name("CradleLink Device"))
            .subject_name(name("CradleLink Session")).public_key(session.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(hours=24)).sign(identity, hashes.SHA256()))

    def verify(conn, leaf, error, depth, ok):
        try:
            item = leaf.to_cryptography()
            current = datetime.now(timezone.utc)
            if (depth != 0 or item.signature_algorithm_oid != x509.SignatureAlgorithmOID.ECDSA_WITH_SHA256
                    or not item.not_valid_before_utc <= current < item.not_valid_after_utc
                    or item.not_valid_after_utc - item.not_valid_before_utc > timedelta(seconds=86700)
                    or not isinstance(item.public_key(), ec.EllipticCurvePublicKey)
                    or not isinstance(item.public_key().curve, ec.SECP256R1)):
                return False
            issuer.verify(item.signature, item.tbs_certificate_bytes, SIGN)
            return True
        except Exception:
            return False

    ctx = SSL.Context(SSL.TLS_CLIENT_METHOD)
    ctx.set_min_proto_version(SSL.TLS1_3_VERSION)
    ctx.set_max_proto_version(SSL.TLS1_3_VERSION)
    ctx.set_options(SSL.OP_NO_TICKET)
    ctx.set_alpn_protos([b"cradlelink-hd1"])
    ctx.set_verify(SSL.VERIFY_PEER, verify)
    ctx.use_certificate(cert)
    ctx.use_privatekey(session)
    return ctx


class Channel:
    def __init__(self, context, reader, writer):
        self.reader, self.writer = reader, writer
        self.tls = SSL.Connection(context, None)
        self.tls.set_connect_state()
        self.sequence = 0

    def flush(self):
        try:
            while True:
                self.writer.write(self.tls.bio_read(65536))
        except SSL.WantReadError:
            pass

    async def read_ssl(self, operation):
        while True:
            try:
                result = operation()
                self.flush()
                return result
            except SSL.WantReadError:
                self.flush()
                data = await self.reader.read(65536)
                if not data:
                    raise ConnectionError
                self.tls.bio_write(data)

    async def read(self, length):
        result = bytearray()
        while len(result) < length:
            data = await self.read_ssl(lambda: self.tls.recv(length - len(result)))
            if not data:
                raise ConnectionError
            result.extend(data)
        return bytes(result)

    def send(self, kind, value=b""):
        self.sequence += 1
        data = HEADER.pack(b"CM", 2, kind, self.sequence, len(value)) + value
        if self.tls.send(data) != len(data):
            raise ConnectionError
        self.flush()


def validate(kind, length):
    fixed = {1: 0, 4: 0, 5: 0, 6: 2, 7: 16, 9: 16, 14: 1, 16: 2, 17: 2, 18: 25, 22: 2, 25: 0, 27: 2}
    if fixed.get(kind) == length:
        return
    if (kind == 2 and 2 <= length <= 8192 and not length % 2
            or kind == 3 and 4 <= length <= 262144 or kind == 15 and 1 <= length <= 4096):
        return
    raise ValueError("Unexpected frame")


def pcm(code):
    value = 255 - code
    magnitude = ((132 + (value & 15) * 8) << ((value >> 4) & 7)) - 132
    return struct.pack("<h", -magnitude if value & 128 else magnitude)


MULAW = tuple(map(pcm, range(256)))


class Media:
    def __init__(self, profile):
        if profile not in (5, 6, 7):
            raise ValueError
        self.audio = profile != 6
        self.video = profile != 5
        self.viewers = 0
        self.rtc_viewers = 0
        self.listeners = {}
        self.channel = None
        self.revoked = False
        self.reset()

    def reset(self):
        self.channel = None
        self.live = self.ready = False
        self.jpeg = None
        self.samples = bytearray()
        self.last_frame = 0
        self.requested = None
        self.last_input = self.last_audio = 0.0
        self.level = None

    def note_level(self, rms, *, audio):
        self.last_input = time.monotonic()
        if audio:
            self.last_audio = self.last_input
        self.level = max(-96, min(0, round(20 * math.log10(max(0.5, rms) / 32768))))

    def demand(self):
        flags = 0
        if self.live:
            flags = int(self.audio and bool(self.viewers or self.listeners)) | (2 if (self.viewers or self.rtc_viewers) and self.video and self.ready else 0)
        if self.channel and flags != self.requested:
            self.channel.send(13, bytes([flags]))
            self.requested = flags
        if not flags & 2:
            self.jpeg = None
        if not self.viewers or not flags & 1:
            self.samples.clear()

    def sample(self, fps=4):
        length = 32000 // fps
        image = self.jpeg if time.monotonic() - self.last_frame < 2 else None
        audio = bytes(self.samples[:length])
        del self.samples[:length]
        return image, audio.ljust(length, b"\0")

    async def session(self, channel, status):
        sequence = 0
        heartbeat = time.monotonic()
        async def pulse():
            while True:
                channel.send(1)
                await channel.writer.drain()
                await asyncio.sleep(1)
        task = asyncio.create_task(pulse())
        try:
            while True:
                async with asyncio.timeout(5 - (time.monotonic() - heartbeat)):
                    magic, version, kind, seq, size = HEADER.unpack(await channel.read(12))
                    if (magic, version, seq) != (b"CM", 2, sequence + 1):
                        raise ValueError
                    validate(kind, size)
                    data = await channel.read(size)
                sequence = seq
                if kind == 1:
                    heartbeat = time.monotonic()
                    self.channel = channel
                elif self.channel is None:
                    continue
                elif kind == 25:
                    self.revoked = True
                    return
                elif kind in (6, 22):
                    self.live = data[0] == 1
                    status(self.live)
                    self.demand()
                elif kind == 17 and self.audio and self.live:
                    self.note_level(int.from_bytes(data, "big"), audio=False)
                elif kind == 14:
                    self.ready = True
                    self.demand()
                elif kind == 5:
                    self.ready = False
                    self.jpeg = None
                    self.demand()
                elif kind == 3 and self.requested and self.requested & 2:
                    self.jpeg, self.last_frame = data, time.monotonic()
                elif kind in (2, 15, 16) and self.requested and self.requested & 1:
                    if kind == 16:
                        count = int.from_bytes(data)
                        if not 1 <= count <= 4096:
                            raise ValueError
                        data = bytes(count * 2)
                    elif kind == 15:
                        data = b"".join(MULAW[b] for b in data)
                    # Measure sender packets before player-specific silence padding.
                    pcm = memoryview(data).cast("h")
                    self.note_level(math.sqrt(sum(x * x for x in pcm) / len(pcm)), audio=True)
                    if self.viewers:
                        self.samples.extend(data)
                        del self.samples[:-16000]
                    for samples in self.listeners.values():
                        samples.extend(data)
                        del samples[:-16000]
                # Do not acknowledge alarms on behalf of a human receiver.
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self.reset()


class Sink:
    def __init__(self):
        self.data = bytearray()

    def write(self, data):
        self.data.extend(data)
        return len(data)

    def take(self):
        chunk = bytes(self.data)
        self.data.clear()
        return chunk


class Encoder:
    """One bounded MPEG-TS source for HA's HLS worker. Never save media."""
    def __init__(self, profile, first_image=None):
        # Keep a stable HLS format for the entire playback session.
        dimension = 0
        if first_image and profile != 5:
            with Image.open(io.BytesIO(first_image), formats=["JPEG"]) as source:
                dimension = max(source.size)
        if dimension > 640:
            self.size, self.fps = (1280, 720), 10
        elif dimension > 320:
            self.size, self.fps = (640, 480), 8
        else:
            self.size, self.fps = (320, 240), 4
        self.samples_per_frame = 16000 // self.fps
        self.sink = Sink()
        self.output = av.open(self.sink, mode="w", format="mpegts")
        self.picture = self.output.add_stream("libx264", rate=self.fps)
        self.picture.width, self.picture.height = self.size
        self.picture.pix_fmt = "yuv420p"
        # HA formats levels below 16 with a single hex digit in HLS CODECS.
        # Signal level 3.0 so Cast receives a valid six-digit AVC identifier.
        self.picture.options = {"preset": "ultrafast", "tune": "zerolatency",
                                "g": str(self.fps), "bf": "0",
                                "level": "3.1" if dimension > 640 else "3.0"}
        self.sound = None
        if profile != 6:
            self.sound = self.output.add_stream("aac", rate=16000)
            self.sound.layout = "mono"
            self.sound.bit_rate = 48000
        self.index = 0

    def encode(self, jpeg, pcm_bytes):
        image = Image.new("RGB", self.size)
        if jpeg:
            with Image.open(io.BytesIO(jpeg), formats=["JPEG"]) as source:
                if max(source.size) > 1280 or min(source.size) > 720:
                    raise ValueError
                image = ImageOps.pad(source.convert("RGB"), image.size)
        frame = av.VideoFrame.from_image(image)
        frame.pts = self.index
        frame.time_base = Fraction(1, self.fps)
        self.output.mux(self.picture.encode(frame))
        if self.sound:
            audio = av.AudioFrame(format="s16", layout="mono", samples=self.samples_per_frame)
            audio.sample_rate = 16000
            audio.time_base = Fraction(1, 16000)
            audio.pts = self.index * self.samples_per_frame
            audio.planes[0].update(pcm_bytes)
            self.output.mux(self.sound.encode(audio))
        self.index += 1
        return self.sink.take()

    def finish(self):
        self.output.mux(self.picture.encode(None))
        if self.sound:
            self.output.mux(self.sound.encode(None))
        self.output.close()
        return self.sink.take()
