#!/usr/bin/env python3
"""Verify source selection, recorded IQ, receiver parameters and the pcap stream."""
import argparse
from collections import Counter
import csv
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

from gnuradio import blocks, gr
import numpy as np
import pmt

from check_mac_receiver import RATES_MBPS, collect, metadata_field
from check_receiver import FLOWGRAPH, TestSource


RECORDINGS = {
    "Sample1_20MHz_Channel36.bin": 5180_000_000,
    "Sample2_20MHz_Channel6.bin": 2437_000_000,
    "Sample3_20MHz_Channel100.bin": 5500_000_000,
}
IQ_BYTES = 8


def verified_frames(pdus):
    payloads = []
    rates = Counter()
    for pdu in pdus:
        metadata = pmt.car(pdu)
        payload = bytes(pmt.u8vector_elements(pmt.cdr(pdu)))
        encoding = metadata_field(metadata, "encoding")
        assert 0 <= encoding < len(RATES_MBPS), encoding
        assert metadata_field(metadata, "dlt") == 105
        assert len(payload) >= 4 and len(payload) + 4 == metadata_field(metadata, "frame bytes")
        assert payload[0] & 3 == 0, "Unexpected frame-control protocol version"
        payloads.append(payload)
        rates[RATES_MBPS[encoding]] += 1
    return payloads, rates


def replay_recordings(receiver_type, directory, filenames=tuple(RECORDINGS)):
    rows = []
    for name in filenames:
        frequency = RECORDINGS[name]
        path = (directory / name).resolve(strict=True)
        nbytes = path.stat().st_size
        assert nbytes and nbytes % IQ_BYTES == 0, (path, nbytes)
        start = time.monotonic()
        receiver = receiver_type(source_mode="file", iq_file=str(path), frequency=frequency)
        consumed = blocks.null_sink(gr.sizeof_gr_complex)
        receiver.connect(receiver.iio_pluto_source_0, consumed)
        payloads, rates = verified_frames(collect(receiver))
        elapsed = time.monotonic() - start
        assert consumed.nitems_read(0) == nbytes // IQ_BYTES
        assert payloads, f"No CRC-valid MAC frames decoded from {path}"
        rows.append(dict(recording=name, frequency_hz=frequency, iq_samples=nbytes // IQ_BYTES,
                         valid_frames=len(payloads), elapsed_s=round(elapsed, 2),
                         **{f"rate_{rate}_mbps": rates[rate] for rate in RATES_MBPS}))
        print(f"{name}: {nbytes // IQ_BYTES:,} IQ samples, {len(payloads)} valid frames, "
              f"{dict(sorted(rates.items()))} Mb/s, {elapsed:.2f} s", flush=True)
    return rows


def known_loss():
    from ieee802_11.receiver_support import KnownFrameLoss, make_test_frame

    def check(expected, observed, matched, missing, duplicates, unexpected):
        block = KnownFrameLoss()
        block.set_expected(pmt.init_u32vector(len(expected), expected))
        for frame_id, sequence in observed:
            frame = make_test_frame(frame_id, sequence=sequence)
            message = pmt.cons(pmt.make_dict(), pmt.init_u8vector(len(frame), list(frame)))
            block.record_decoded(message)
        assert block.snapshot() == dict(expected=len(expected), matched=matched, missing=missing,
                                        duplicates=duplicates, unexpected=unexpected,
                                        loss_rate=missing / len(expected) if expected else 0)

    check([], [], 0, 0, 0, 0)
    check([0, 1, 2], [(1, 1), (2, 2), (0, 0)], 3, 0, 0, 0)
    check(list(range(8)), [(0, 0), (1, 1), (6, 6), (7, 7)], 4, 4, 0, 0)
    check([0, 2**32 - 1], [(2**32 - 1, 4095), (0, 0), (0, 0), (25, 1)], 2, 0, 1, 1)
    print("Known-frame loss: empty manifest, zero loss, burst loss, duplicate, foreign ID, wrap")


def synthetic_run(receiver_type, seed, frames, **options):
    receiver = receiver_type(source_mode="synthetic", seed=seed, synthetic_frames=frames, **options)
    payloads, _ = verified_frames(collect(receiver))
    stats = receiver.frame_loss.snapshot()
    assert stats["expected"] == frames
    assert stats["matched"] == len(payloads)
    assert stats["matched"] + stats["missing"] == frames
    assert stats["duplicates"] == stats["unexpected"] == 0
    return payloads, stats


def synthetic_sweep(receiver_type):
    from ieee802_11 import receiver_support

    frames = 32
    seed = 20261204
    baseline, stats = synthetic_run(receiver_type, seed, frames)
    assert stats["matched"] == frames, stats
    assert synthetic_run(receiver_type, seed, frames) == (baseline, stats)
    other, other_stats = synthetic_run(receiver_type, seed + 1, frames)
    assert other != baseline and other_stats["matched"] == frames
    empty, empty_stats = synthetic_run(receiver_type, 2**32 - 1, 0)
    assert not empty and empty_stats["loss_rate"] == 0
    print(f"Synthetic: {frames} fixtures matched, same seed repeated exactly, other seed differed")

    iq, manifest = receiver_support.synthetic_iq(seed, frames)
    guard = receiver_support.SYNTHETIC_GUARD
    slot = (len(iq) - guard) // frames
    iq[guard + 6 * slot:guard + 10 * slot] = 0
    with patch.object(receiver_support, "synthetic_iq", return_value=(iq, manifest)):
        observed, stats = synthetic_run(receiver_type, seed, frames)
    assert observed == baseline[:6] + baseline[10:]
    assert stats["missing"] == 4 and stats["loss_rate"] == 4 / frames
    print("Synthetic burst: four IQ slots removed, exact missing count 4/32")

    rows = []
    for name, values in (("threshold", (0.25, 0.6, 0.8, 0.95, 1.0)),
                         ("correlation_window", (1, 24, 48, 96, 128))):
        for value in values:
            _, stats = synthetic_run(receiver_type, seed, frames, **{name: value})
            if name == "threshold" and value == 1:
                assert stats["matched"] == 0, stats
            rows.append(dict(parameter=name, value=value, **stats))
            print(f"Synthetic {name}={value}: {stats['matched']}/{frames} matched")
    return rows


def verify_controls(receiver_type, directory):
    class MockPluto(TestSource):
        def __init__(self):
            super().__init__(blocks.vector_source_c(np.zeros(256, dtype=np.complex64)))
            self.modes = []
            self.gains = []

        def set_gain_mode(self, channel, mode):
            self.modes.append((channel, mode))

        def set_gain(self, channel, gain):
            self.gains.append((channel, gain))

    gain_rows = []
    for gain in (0, 32, 64, 73):
        source = MockPluto()
        with patch("gnuradio.iio.fmcomms2_source_fc32", return_value=source):
            receiver = receiver_type(source_mode="pluto", pluto_uri="mock", manual_gain=gain)
        assert source.modes == [(0, "manual")], source.modes
        assert source.gains == [(0, gain)], source.gains
        gain_rows.append(dict(requested_db=gain, delivered_db=source.gains[0][1]))
        receiver.set_manual_gain(73 - gain)
        assert source.gains[-1] == (0, 73 - gain), source.gains
        del receiver
    print("Pluto control: mocked IIO manual gain set at 0, 32, 64 and 73 dB")

    receiver = receiver_type(source_mode="synthetic", synthetic_frames=0)
    receiver.set_threshold(0.65)
    assert receiver.epy_block_0.threshold == 0.65
    receiver.set_correlation_window(24)
    np.testing.assert_allclose(receiver.fir_filter_xxx_0.taps(), [1 / 24] * 24)
    np.testing.assert_allclose(receiver.fir_filter_xxx_0_0.taps(), [1 / 24] * 24)

    for name, values in {"threshold": (0, 1.01, float("nan")),
                         "correlation_window": (0, 129, 1.5),
                         "manual_gain": (-1, 74, float("inf")),
                         "seed": (-1, 2**32), "synthetic_frames": (-1, 4097),
                         "source_mode": ("invalid",)}.items():
        for value in values:
            options = {"source_mode": "synthetic"}
            options[name] = value
            try:
                receiver_type(**options)
            except ValueError:
                continue
            raise AssertionError(f"Accepted invalid {name}={value!r}")

    partial_iq = directory / "partial.bin"
    partial_iq.write_bytes(bytes(IQ_BYTES - 1))
    for path in (partial_iq, directory / "missing.bin"):
        try:
            receiver_type(source_mode="file", iq_file=str(path))
        except ValueError:
            continue
        raise AssertionError(f"Accepted invalid IQ file {path}")
    print("Parameter bounds exercised, including invalid mode and non-finite numeric values")
    return gain_rows


def pcap_stream(receiver_type, directory):
    fifo = directory / "cdig.fifo"
    os.mkfifo(fifo, 0o600)
    uncaptured, _ = synthetic_run(receiver_type, 7, 8, pcap_fifo=str(fifo))
    assert len(uncaptured) == 8
    reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
    try:
        expected, _ = synthetic_run(receiver_type, 7, 8, pcap_fifo=str(fifo))
        chunks = []
        while True:
            try:
                chunk = os.read(reader, 65_536)
            except BlockingIOError:
                break
            if not chunk:
                break
            chunks.append(chunk)
    finally:
        os.close(reader)
    data = b"".join(chunks)
    assert len(data) >= 24, "pcap stream contains no global header"
    magic, major, minor, _, _, snaplen, linktype = struct.unpack_from("<IHHIIII", data)
    assert (magic, major, minor, linktype) == (0xA1B2C3D4, 2, 4, 105)
    received = []
    offset = 24
    while offset < len(data):
        _, usec, capture_len, original_len = struct.unpack_from("<IIII", data, offset)
        offset += 16
        assert usec < 1_000_000 and 0 < capture_len == original_len <= snaplen
        assert offset + capture_len <= len(data)
        received.append(data[offset:offset + capture_len])
        offset += capture_len
    assert received == expected == uncaptured
    print("Wireshark FIFO: pcap linktype 105, eight complete records match decoded MPDUs")
    return data


def write_csv(path, rows):
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recordings", type=Path, help="Directory containing all three teacher files")
    parser.add_argument("--recording", action="append", choices=RECORDINGS,
                        help="Replay a specific recording, repeatable (default: all three)")
    parser.add_argument("--csv-dir", type=Path, help="Save measured CSV tables and the synthetic pcap")
    args = parser.parse_args()
    if args.recording is not None and args.recordings is None:
        parser.error("--recording requires --recordings")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt5 import Qt

    app = Qt.QApplication([])
    with tempfile.TemporaryDirectory(prefix="cdig-sources-") as build:
        subprocess.run(["grcc", "-o", build, str(FLOWGRAPH)], check=True)
        sys.path.insert(0, build)
        from CDIG_full import CDIG_full

        known_loss()
        gains = verify_controls(CDIG_full, Path(build))
        sweep = synthetic_sweep(CDIG_full)
        pcap = pcap_stream(CDIG_full, Path(build))
        if args.csv_dir is not None:
            args.csv_dir.mkdir(parents=True, exist_ok=True)
            write_csv(args.csv_dir / "synthetic_sweep.csv", sweep)
            write_csv(args.csv_dir / "mock_gain.csv", gains)
            (args.csv_dir / "synthetic.pcap").write_bytes(pcap)
        if args.recordings is not None:
            recordings = replay_recordings(CDIG_full, args.recordings,
                                           args.recording or tuple(RECORDINGS))
            if args.csv_dir is not None:
                write_csv(args.csv_dir / "teacher_recordings.csv", recordings)
    app.quit()


if __name__ == "__main__":
    main()
