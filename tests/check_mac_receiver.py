#!/usr/bin/env python3
"""Check the full CDIG IQ-to-MAC path using generated frames or USB Pluto."""
import argparse
from collections import Counter
import math
import os
import struct
import subprocess
import sys
import tempfile
import zlib

from gnuradio import blocks
import numpy as np
import pmt

from check_receiver import DATA, FLOWGRAPH, PILOTS, channel, limit_hardware_samples, new_receiver
from check_receiver import signal_tones, waveform

RATES_MBPS = (6, 9, 12, 18, 24, 36, 48, 54)
RATE_WORDS = (13, 15, 5, 7, 9, 11, 1, 3)
DATA_BITS = (24, 36, 48, 72, 96, 144, 192, 216)
ADDRESS_1 = bytes.fromhex("02 00 00 00 00 01")
ADDRESS_2 = bytes.fromhex("02 00 00 00 00 02")
ADDRESS_3 = bytes.fromhex("02 00 00 00 00 03")


def data_tones(psdu, encoding):
    import ieee802_11

    bpsc = (1, 2, 4, 6)[encoding // 2]
    bits_per_symbol = DATA_BITS[encoding]
    ncbps = 48 * bpsc
    nsymbols = math.ceil((16 + 8 * len(psdu) + 6) / bits_per_symbol)
    payload = np.unpackbits(np.frombuffer(psdu, dtype=np.uint8), bitorder="little")
    data = np.zeros(nsymbols * bits_per_symbol, dtype=np.uint8)
    data[16:16 + len(payload)] = payload
    scrambler = 93
    for i, bit in enumerate(data):
        feedback = ((scrambler >> 6) ^ (scrambler >> 3)) & 1
        data[i] = bit ^ feedback
        scrambler = ((scrambler << 1) | feedback) & 127
    data[16 + len(payload):22 + len(payload)] = 0

    register = 0
    coded = []
    for bit in data:
        register = ((register << 1) | int(bit)) & 127
        coded.extend((register & mask).bit_count() & 1 for mask in (0o155, 0o117))
    puncture = (1, 1)
    if encoding == 6:
        puncture = (1, 1, 1, 0)
    elif encoding in (1, 3, 5, 7):
        puncture = (1, 1, 1, 0, 0, 1)
    coded = np.asarray(coded)[np.resize(puncture, len(coded)).astype(bool)]
    coded = coded.reshape(-1, ncbps)

    s = max(1, bpsc // 2)
    k = np.arange(ncbps)
    i = (ncbps // 16) * (k % 16) + k // 16
    j = s * (i // s) + (i + ncbps - (16 * i) // ncbps) % s
    interleaved = np.empty_like(coded)
    interleaved[:, j] = coded
    decisions = interleaved.reshape(-1, 48, bpsc) @ (1 << np.arange(bpsc))
    modulations = (ieee802_11.constellation_bpsk, ieee802_11.constellation_qpsk,
                   ieee802_11.constellation_16qam, ieee802_11.constellation_64qam)
    points = np.asarray(modulations[encoding // 2]().points())
    return points[decisions]


def iq_frame(preamble, mac, encoding, good_crc=True):
    checksum = zlib.crc32(mac) ^ (0 if good_crc else 1)
    psdu = mac + struct.pack("<I", checksum)
    rate_bits = [(RATE_WORDS[encoding] >> shift) & 1 for shift in range(3, -1, -1)]
    signal = signal_tones(rate_bits, len(psdu))
    tones = np.vstack((signal, data_tones(psdu, encoding)))
    scrambler = 127
    frame = [preamble]
    for values in tones:
        bit = ((scrambler >> 6) ^ (scrambler >> 3)) & 1
        scrambler = ((scrambler << 1) | bit) & 127
        symbol = np.zeros(64, dtype=np.complex64)
        symbol[DATA] = values
        symbol[PILOTS] = np.array([1, 1, 1, -1]) * (1 - 2 * bit)
        iq = np.fft.ifft(symbol)
        frame.extend((iq[-16:], iq))
    return np.concatenate(frame)


def data_frame(sequence):
    return (struct.pack("<HH", 0x0008, 314) + ADDRESS_1 + ADDRESS_2 + ADDRESS_3
            + struct.pack("<H", sequence << 4) + b"Known CDIG test payload")


def mac_frames():
    beacon = (struct.pack("<HH", 0x0080, 0) + ADDRESS_1 + ADDRESS_2 + ADDRESS_3
              + struct.pack("<H", 17 << 4) + bytes(12) + b"\x00\x04CDIG")
    ack = struct.pack("<HH", 0x00D4, 76) + ADDRESS_1
    rts = struct.pack("<HH", 0x00B4, 98) + ADDRESS_1 + ADDRESS_2
    frames = [(data_frame(mcs), mcs, "Data", True) for mcs in range(8)]
    return [*frames, (beacon, 0, "Beacon", True), (ack, 2, "ACK", True),
            (rts, 4, "RTS", True), (data_frame(50), 0, "Data", False)]


def metadata_field(metadata, key):
    return pmt.to_python(pmt.dict_ref(metadata, pmt.intern(key), pmt.PMT_NIL))


def collect(receiver, samples=None):
    if samples is not None:
        limit_hardware_samples(receiver, samples)
    sink = blocks.message_debug()
    receiver.msg_disconnect(receiver.parse_mac, "out", receiver.decoded_frames, "print")
    receiver.msg_disconnect(receiver.frame_loss, "stats", receiver.frame_loss_stats, "print")
    receiver.msg_connect(receiver.parse_mac, "out", sink, "store")
    receiver.run()
    return [sink.get_message(i) for i in range(sink.num_messages())]


def synthetic(receiver_type):
    preamble = waveform(np.random.default_rng(42), 1)[0][:320]
    samples = [np.zeros(487)]
    frames = mac_frames()
    for i, (mac, encoding, _, good_crc) in enumerate(frames):
        iq = iq_frame(preamble, mac, encoding, good_crc)
        taps = [0.8 + 0.25j, 0, 0.06 - 0.04j]
        samples.extend((channel(iq, taps, (-1)**i * 80_000), np.zeros(121)))
    source = blocks.vector_source_c(np.concatenate(samples, dtype=np.complex64))
    receiver = new_receiver(receiver_type, source=source)
    pdus = collect(receiver)
    expected = frames[:-1]
    assert len(pdus) == len(expected), (len(pdus), len(expected))
    for pdu, (mac, encoding, subtype, _) in zip(pdus, expected):
        metadata = pmt.car(pdu)
        assert bytes(pmt.u8vector_elements(pmt.cdr(pdu))) == mac
        assert metadata_field(metadata, "encoding") == encoding
        assert metadata_field(metadata, "frame bytes") == len(mac) + 4
        assert metadata_field(metadata, "subtype") == subtype
        if subtype in ("Data", "Beacon"):
            assert metadata_field(metadata, "address 2") == "02:00:00:00:00:02"
            sequence = 17 if subtype == "Beacon" else encoding
            assert metadata_field(metadata, "sequence number") == sequence
        if subtype == "Beacon":
            assert metadata_field(metadata, "ssid") == "CDIG"
        if subtype in ("ACK", "RTS"):
            assert metadata_field(metadata, "ra") == "02:00:00:00:00:01"
            assert pmt.dict_has_key(metadata, pmt.intern("ta")) == (subtype == "RTS")
    print("Generated IQ: all 8 legacy rates, Beacon, ACK and RTS decoded and parsed")
    print("11 exact MAC payloads and metadata verified; 1 bad FCS rejected")


def hardware(receiver_type, uri, channels, samples):
    total = 0
    for number in channels:
        frequency = (2407 + 5 * number) * 1_000_000
        receiver = receiver_type(source_mode="pluto", frequency=frequency, pluto_uri=uri)
        pdus = collect(receiver, samples)
        types = Counter(metadata_field(pmt.car(pdu), "subtype") or "unknown" for pdu in pdus)
        rates = Counter(RATES_MBPS[metadata_field(pmt.car(pdu), "encoding")] for pdu in pdus)
        print(f"Pluto channel {number}: {samples:,} samples, {len(pdus)} CRC-valid parsed frames")
        print(f"  Subtypes: {dict(types)}")
        print(f"  Legacy rates (Mb/s): {dict(rates)}")
        total += len(pdus)
    if not total:
        raise SystemExit("No CRC-valid legacy MAC frame was observed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pluto-uri")
    parser.add_argument("--channels", type=int, nargs="+", default=[11])
    parser.add_argument("--samples", type=int, default=30_000_000)
    args = parser.parse_args()
    if args.samples <= 0 or any(n not in range(1, 14) for n in args.channels):
        parser.error("Use channels 1–13 and a positive sample count.")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt5 import Qt

    app = Qt.QApplication([])
    with tempfile.TemporaryDirectory(prefix="cdig-full-") as build:
        subprocess.run(["grcc", "-o", build, str(FLOWGRAPH)], check=True)
        sys.path.insert(0, build)
        from CDIG_full import CDIG_full

        if args.pluto_uri:
            hardware(CDIG_full, args.pluto_uri, args.channels, args.samples)
        else:
            synthetic(CDIG_full)
    app.quit()


if __name__ == "__main__":
    main()
