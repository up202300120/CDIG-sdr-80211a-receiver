# SPDX-License-Identifier: GPL-3.0-or-later
"""Source selection, known-frame accounting, and live pcap output."""

from collections import Counter
import errno
import logging
import os
from pathlib import Path
import stat
import struct
import sys
from threading import Lock
import time
import zlib

from gnuradio import blocks, gr
import numpy as np
import pmt


SYNTHETIC_GUARD = 512
_FRAME_HEADER = bytes.fromhex("08000000 020000000001 020000000002 020000000003")
_FRAME_ID = struct.Struct("<8sI")
_FRAME_MAGIC = b"CDIGtest"
_CARRIERS = np.r_[np.arange(-26, 0), np.arange(1, 27)]
_PILOTS = np.array([-21, -7, 7, 21])
_DATA = np.setdiff1d(_CARRIERS, _PILOTS)
_PCAP_FRAME = struct.Struct("<IIII")


def validated_threshold(value):
    if not 0 < value <= 1:
        raise ValueError("threshold must be greater than 0 and at most 1")
    return float(value)


def correlation_taps(count):
    if not isinstance(count, int) or not 1 <= count <= 128:
        raise ValueError("correlation_window must be an integer from 1 to 128 samples")
    return [1.0 / count] * count


def _validated_gain(value):
    if not 0 <= value <= 73:
        raise ValueError("manual_gain must be from 0 to 73 dB")
    return float(value)


def make_test_frame(frame_id, sequence=0, payload=b""):
    """Build the raw MAC data frame used by the local synthetic transmitter."""
    return (_FRAME_HEADER + struct.pack("<H", sequence << 4)
            + _FRAME_ID.pack(_FRAME_MAGIC, frame_id) + payload)


def _convolutional_code(bits):
    register = 0
    coded = []
    for bit in bits:
        register = ((register << 1) | int(bit)) & 127
        coded.extend((register & mask).bit_count() & 1 for mask in (0o155, 0o117))
    return np.asarray(coded, dtype=np.int8)


def _legacy_preamble():
    short = np.zeros(64, dtype=np.complex64)
    short[[-24, -20, -16, -12, -8, -4, 4, 8, 12, 16, 20, 24]] = (
        np.sqrt(13 / 6) * (1 + 1j) * np.array([1, -1, 1, -1, -1, 1, -1, -1, 1, 1, 1, 1])
    )
    long = np.zeros(64, dtype=np.complex64)
    signs = "++--++-+-++++++--++-+-++++" "+--++-+-+-----++--+-+-++++"
    long[_CARRIERS] = [1 if sign == "+" else -1 for sign in signs]
    stf = np.tile(np.fft.ifft(short)[:16], 10)
    ltf = np.fft.ifft(long)
    return np.concatenate((stf, ltf[-32:], ltf, ltf))


def _bpsk_symbols(frame):
    psdu = frame + struct.pack("<I", zlib.crc32(frame))
    header = [1, 1, 0, 1, 0, *(len(psdu) >> bit & 1 for bit in range(12))]
    header += [sum(header) % 2, *([0] * 6)]

    payload = np.unpackbits(np.frombuffer(psdu, dtype=np.uint8), bitorder="little")
    tail = 16 + len(payload)
    bits = np.zeros(((tail + 6 + 23) // 24) * 24, dtype=np.uint8)
    bits[16:tail] = payload
    register = 93
    for i in range(len(bits)):
        bit = ((register >> 6) ^ (register >> 3)) & 1
        bits[i] ^= bit
        register = ((register << 1) | bit) & 127
    bits[tail:tail + 6] = 0
    encoded = np.r_[_convolutional_code(header), _convolutional_code(bits)]
    decisions = encoded.reshape(-1, 3, 16).transpose(0, 2, 1).reshape(-1, 48)

    tones = np.zeros((len(decisions), 64), dtype=np.complex64)
    tones[:, _DATA] = 2 * decisions - 1
    register = 127
    for row in tones:
        bit = ((register >> 6) ^ (register >> 3)) & 1
        register = ((register << 1) | bit) & 127
        row[_PILOTS] = np.array([1, 1, 1, -1]) * (1 - 2 * bit)
    symbols = np.fft.ifft(tones, axis=1)
    return np.concatenate((symbols[:, -16:], symbols), axis=1).ravel()


def synthetic_manifest(source_mode, seed, frame_count):
    """Return the planned frame IDs for the synthetic source."""
    if source_mode != "synthetic":
        return None
    if not isinstance(seed, int) or not 0 <= seed < 2**32:
        raise ValueError("seed must be an integer from 0 to 4294967295")
    if not isinstance(frame_count, int) or not 0 <= frame_count <= 4096:
        raise ValueError("synthetic_frames must be an integer from 0 to 4096")
    rng = np.random.default_rng(seed)
    return tuple(map(int, rng.choice(2**32, frame_count, replace=False)))


def synthetic_iq(seed, frame_count):
    """Generate reproducible 20 MS/s legacy 6 Mb/s IQ and an independent manifest."""
    ids = synthetic_manifest("synthetic", seed, frame_count)
    rng = np.random.default_rng(seed)
    guard = np.zeros(SYNTHETIC_GUARD, dtype=np.complex64)
    preamble = _legacy_preamble()
    samples = [guard]
    for sequence, frame_id in enumerate(ids):
        mac = make_test_frame(frame_id, sequence, rng.bytes(24))
        iq = np.r_[preamble, _bpsk_symbols(mac)]
        amplitude = rng.uniform(0.65, 1.0)
        phase = rng.uniform(-np.pi, np.pi)
        cfo_hz = rng.uniform(-100_000, 100_000)
        iq *= amplitude * np.exp(1j * (phase + 2 * np.pi * cfo_hz * np.arange(len(iq)) / 20e6))
        samples.extend((iq.astype(np.complex64), guard))
    return np.concatenate(samples), ids


class ReceiverSource(gr.hier_block2):
    """Instantiate only the chosen source, so recorded IQ needs no Pluto connection."""

    def __init__(self, mode, iq_file, seed, synthetic_frames, frequency, uri, samp_rate, manual_gain):
        super().__init__("Receiver IQ Source", gr.io_signature(0, 0, 0),
                         gr.io_signature(1, 1, gr.sizeof_gr_complex))
        gain = _validated_gain(manual_gain)
        self.pluto = None
        if mode == "pluto":
            from gnuradio import iio

            self.pluto = source = iio.fmcomms2_source_fc32(
                uri or iio.get_pluto_uri(), [True, True], 262144
            )
            source.set_len_tag_key("")
            source.set_frequency(frequency)
            source.set_samplerate(samp_rate)
            source.set_gain_mode(0, "manual")
            source.set_gain(0, gain)
            source.set_quadrature(True)
            source.set_rfdc(True)
            source.set_bbdc(True)
            source.set_filter_params("Auto", "", 0, 0)
        elif mode == "file":
            path = Path(iq_file).expanduser()
            if not path.is_file() or path.stat().st_size % gr.sizeof_gr_complex:
                raise ValueError("iq_file must be a regular file of complete cf32 samples")
            if sys.byteorder != "little":
                raise ValueError("little-endian IQ replay requires a little-endian host")
            source = blocks.file_source(gr.sizeof_gr_complex, str(path), False)
        elif mode == "synthetic":
            iq, _ = synthetic_iq(seed, synthetic_frames)
            source = blocks.vector_source_c(iq, False)
        else:
            raise ValueError("source_mode must be pluto, file, or synthetic")
        self.source = source
        self.connect(self.source, self)

    def set_frequency(self, frequency):
        if self.pluto is not None:
            self.pluto.set_frequency(frequency)

    def set_manual_gain(self, value):
        gain = _validated_gain(value)
        if self.pluto is not None:
            self.pluto.set_gain(0, gain)


def _pdu_bytes(message):
    if not pmt.is_pair(message) or not pmt.is_dict(pmt.car(message)):
        return None
    payload = pmt.cdr(message)
    if pmt.is_u8vector(payload):
        return bytes(pmt.u8vector_elements(payload))
    return None


class KnownFrameLoss(gr.basic_block):
    """Compare decoded synthetic frame IDs against the source's manifest."""

    def __init__(self, initial_manifest=None):
        super().__init__("Known-frame loss monitor", in_sig=None, out_sig=None)
        self.lock = Lock()
        self.initial_manifest = None if initial_manifest is None else frozenset(initial_manifest)
        self.expected = self.initial_manifest
        self.decoded = Counter()
        self.stats_port = pmt.intern("stats")
        for name, handler in (("expected", self.set_expected), ("decoded", self.record_decoded)):
            port = pmt.intern(name)
            self.message_port_register_in(port)
            self.set_msg_handler(port, handler)
        self.message_port_register_out(self.stats_port)

    def start(self):
        with self.lock:
            self.expected = self.initial_manifest
            self.decoded.clear()
            if self.expected is not None:
                self._publish()
        return True

    def set_expected(self, message):
        if pmt.is_u32vector(message):
            with self.lock:
                self.expected = set(pmt.u32vector_elements(message))
                self._publish()

    def record_decoded(self, message):
        frame = _pdu_bytes(message)
        if frame is None or len(frame) < 24 + _FRAME_ID.size:
            return
        magic, frame_id = _FRAME_ID.unpack_from(frame, 24)
        if frame[4:22] != _FRAME_HEADER[4:22] or magic != _FRAME_MAGIC:
            return
        with self.lock:
            self.decoded[frame_id] += 1
            if self.expected is not None:
                self._publish()

    def snapshot(self):
        with self.lock:
            return self._snapshot()

    def _snapshot(self):
        expected_ids = self.expected or set()
        matched = self.decoded.keys() & expected_ids
        missing = len(expected_ids) - len(matched)
        return {
            "expected": len(expected_ids),
            "matched": len(matched),
            "missing": missing,
            "duplicates": sum(self.decoded[frame_id] - 1 for frame_id in matched),
            "unexpected": sum(self.decoded[frame_id] for frame_id in self.decoded.keys() - expected_ids),
            "loss_rate": missing / len(expected_ids) if expected_ids else 0.0,
        }

    def _publish(self):
        self.message_port_pub(self.stats_port, pmt.to_pmt(self._snapshot()))


class PcapFifo(gr.basic_block):
    """Send raw 802.11 records to a local capture reader without blocking the DSP."""

    def __init__(self, fifo):
        super().__init__("Wireshark live capture", in_sig=None, out_sig=None)
        self.fifo = Path(fifo).expanduser() if fifo else None
        if self.fifo is not None and not self.fifo.is_fifo():
            raise ValueError(f"pcap_fifo must be a named pipe: {self.fifo}")
        self.fd = None
        self.snaplen = 0
        self.dropped = 0
        self.log = logging.getLogger(__name__)
        port = pmt.intern("in")
        self.message_port_register_in(port)
        self.set_msg_handler(port, self._record)

    def start(self):
        self.dropped = 0
        if self.fifo is None:
            return True
        try:
            self.fd = os.open(self.fifo, os.O_WRONLY | os.O_NONBLOCK)
            if not stat.S_ISFIFO(os.fstat(self.fd).st_mode):
                raise ValueError("the path is no longer a named pipe")
            self.snaplen = min(65535, os.fpathconf(self.fd, "PC_PIPE_BUF") - _PCAP_FRAME.size)
            header = struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, self.snaplen, 105)
            os.write(self.fd, header)
        except (OSError, ValueError) as exc:
            self.stop()
            if isinstance(exc, OSError) and exc.errno == errno.ENXIO:
                self.log.error("Start the Wireshark reader before opening %s", self.fifo)
            else:
                self.log.error("Could not start live capture on %s: %s", self.fifo, exc)
        return True

    def stop(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        if self.dropped:
            self.log.warning("Dropped %d live capture records", self.dropped)
        return True

    def _record(self, message):
        if self.fd is None:
            return
        frame = _pdu_bytes(message)
        if frame:
            seconds, micros = divmod(time.time_ns() // 1000, 1_000_000)
            captured = frame[:self.snaplen]
            record = _PCAP_FRAME.pack(seconds, micros, len(captured), len(frame)) + captured
            try:
                os.write(self.fd, record)
            except BlockingIOError:
                self.dropped += 1
            except BrokenPipeError:
                os.close(self.fd)
                self.fd = None
                self.log.warning("Wireshark reader closed the capture pipe")
