#!/usr/bin/env python3
"""Exercise the compiled GRC receiver with known IQ or a USB Pluto."""
import argparse
import importlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from gnuradio import blocks, gr
import numpy as np
import pmt


FLOWGRAPH = Path(__file__).resolve().parents[1] / "src" / "CDIG_full.grc"
RATE = 20_000_000
CARRIERS = np.r_[np.arange(-26, 0), np.arange(1, 27)]
PILOTS = np.array([-21, -7, 7, 21])
DATA = np.setdiff1d(CARRIERS, PILOTS)
TAG = pmt.intern("wifi_start")


def signal_tones(rate_bits, length):
    header = [*rate_bits, 0, *(length >> bit & 1 for bit in range(12))]
    header.extend([sum(header) % 2, 0, 0, 0, 0, 0, 0])
    state = 0
    coded = []
    for bit in header:
        state = ((state << 1) | bit) & 127
        coded.extend(2 * ((state & mask).bit_count() % 2) - 1
                     for mask in (0o155, 0o117))
    return np.asarray(coded).reshape(3, 16).T.ravel()


def waveform(rng, count, phase_slope=0.0):
    """Build the legacy preamble and SIGNAL/DATA-shaped vectors in FFT order."""
    short = np.zeros(64, dtype=complex)
    short_bins = [-24, -20, -16, -12, -8, -4, 4, 8, 12, 16, 20, 24]
    short[short_bins] = np.sqrt(13 / 6) * (1 + 1j) * np.array(
        [1, -1, 1, -1, -1, 1, -1, -1, 1, 1, 1, 1]
    )
    ltf = np.zeros(64, dtype=complex)
    signs = "++--++-+-++++++--++-+-++++" "+--++-+-+-----++--+-+-++++"
    ltf[CARRIERS] = [1 if sign == "+" else -1 for sign in signs]
    stf = np.tile(np.fft.ifft(short)[:16], 10)
    lts = np.fft.ifft(ltf)
    expected = rng.choice([-1, 1], (count, 48)) + 1j * rng.choice([-1, 1], (count, 48))
    expected = expected / np.sqrt(2)
    expected[0] = signal_tones((1, 1, 0, 1), 32)
    symbols = [stf, lts[-32:], lts, lts]
    scrambler = 127
    for index, data in enumerate(expected):
        bit = ((scrambler >> 6) ^ (scrambler >> 3)) & 1
        scrambler = ((scrambler << 1) & 127) | bit
        tones = np.zeros(64, dtype=complex)
        tones[DATA] = data
        tones[PILOTS] = np.array([1, 1, 1, -1]) * (1 - 2 * bit)
        tones[CARRIERS] *= np.exp(1j * (index * 0.21 + phase_slope * CARRIERS))
        symbol = np.fft.ifft(tones)
        symbols.extend((symbol[-16:], symbol))
    return np.concatenate(symbols), expected


def channel(iq, taps, offset_hz):
    phase = 2 * np.pi * offset_hz * np.arange(len(iq)) / RATE
    return np.convolve(iq, taps)[:len(iq)] * np.exp(1j * phase)


def frame_tags(sink):
    return [tag for tag in sink.tags() if pmt.eq(tag.key, TAG)]


def limit_hardware_samples(receiver, samples):
    source = receiver.iio_pluto_source_0
    head = blocks.head(gr.sizeof_gr_complex, samples)
    for port in (receiver.blocks_complex_to_mag_squared_0, receiver.blocks_delay_0,
                 (receiver.blocks_multiply_xx_0, 0), (receiver.epy_block_0, 0),
                 receiver.input_spectrum):
        receiver.disconnect(source, port)
        receiver.connect(head, port)
    receiver.connect(source, head)


def monitor(receiver, hardware_samples=None):
    """Attach validation probes to the generated graph without changing its DSP."""
    corrected = blocks.vector_sink_c(48)
    receiver.connect(receiver.epy_block_2, corrected)
    if hardware_samples is not None:
        limit_hardware_samples(receiver, hardware_samples)
    return corrected


def synthetic(receiver_type):
    rng = np.random.default_rng(20261203)
    tests = [
        ("ideal, short frame", [(1, [1], 0, 0)], 0, 4096),
        ("multipath, CFO and phase slope",
         [(132, [0.8 + 0.25j, 0, 0.21 - 0.07j], 117_000, 0.045)], 0.001, 4096),
        ("closely spaced frames and small work calls",
         [(12, [0.55 + 0.31j, 0.09j], -93_000, -0.035),
          (17, [0.43 - 0.29j, 0, -0.16j], 81_000, 0.039)], 0.001, 128),
        ("reject false preamble and reacquire", [(3, [0.8], 40_000, 0)], 0, 128),
        ("silence", [], 0, 128),
        ("noise", [], 0.01, 128),
    ]
    for name, frames, noise, max_items in tests:
        samples = [np.zeros(487)]
        if name.startswith("reject false"):
            samples.extend((0.08 * np.exp(2j * np.pi * np.arange(240) / 16),
                            np.zeros(210)))
        references = []
        for count, taps, cfo, slope in frames:
            if references:
                samples.append(np.zeros(77))
            iq, reference = waveform(rng, count, slope)
            samples.append(channel(iq, taps, cfo))
            references.append(reference)
        # Leave a short guard after the last symbol for the aligned VOLK
        # blocks, which can retain a partial batch at the end of finite IQ.
        samples.append(np.zeros(64 if frames else 1800))
        iq = np.concatenate(samples, dtype=np.complex64)
        iq += noise * (rng.normal(size=iq.size) + 1j * rng.normal(size=iq.size))

        source = blocks.vector_source_c(iq.astype(np.complex64))
        receiver = new_receiver(receiver_type, source=source)
        # The Qt frequency sink needs larger work buffers than this DSP test permits.
        receiver.disconnect(receiver.iio_pluto_source_0, receiver.input_spectrum)
        sink = monitor(receiver)
        receiver.run(max_items)
        output = np.asarray(sink.data()).reshape(-1, 48)
        tags = frame_tags(sink)
        assert len(tags) == len(references), (name, len(tags), len(references))
        for index, (tag, reference, frame) in enumerate(zip(tags, references, frames), 1):
            actual = output[tag.offset:tag.offset + len(reference)]
            assert actual.shape == reference.shape, (name, actual.shape, reference.shape)
            evm = 100 * np.sqrt(np.mean(np.abs(actual - reference)**2))
            cfo = pmt.to_double(tag.value) * RATE / (2 * np.pi)
            errors = np.count_nonzero(np.sign(actual.real) != np.sign(reference.real))
            errors += np.count_nonzero(
                np.sign(actual[1:].imag) != np.sign(reference[1:].imag))
            limit = 0.02 if not noise else 5.0
            assert decode_signal(actual[0]) == (6, 32), (name, index)
            assert evm < limit and errors == 0, (name, index, evm, errors)
            assert abs(cfo - frame[2]) < (1 if not noise else 2500), (name, cfo)
            print(f"{name}, frame {index}: {len(actual)} symbols, {evm:.3f}% RMS EVM, "
                  f"{errors} decision errors, CFO {cfo:+.0f} Hz (injected {frame[2]:+d} Hz)")
        if not frames:
            assert not output.size
            print(f"{name}: no frame tags or equalized symbols")


class TestSource(gr.hier_block2):
    """Supply generated IQ at the original Pluto source's stream port."""

    def __init__(self, source):
        super().__init__("Test IQ source", gr.io_signature(0, 0, 0),
                         gr.io_signature(1, 1, gr.sizeof_gr_complex))
        self.connect(source, self)

    def ignore_setting(self, *args):
        pass

    set_len_tag_key = set_frequency = set_samplerate = set_gain_mode = ignore_setting
    set_gain = set_quadrature = set_rfdc = set_bbdc = set_filter_params = ignore_setting


def new_receiver(receiver_type, source=None, **options):
    options.setdefault("source_mode", "pluto")
    if source is None:
        return receiver_type(**options)
    from unittest.mock import patch

    # Keep every generated DSP block and every connection intact.
    with patch("gnuradio.iio.fmcomms2_source_fc32", return_value=TestSource(source)):
        return receiver_type(pluto_uri="synthetic", **options)


def decode_signal(symbol):
    """Validate a captured legacy SIGNAL symbol by its rate, parity and tail."""
    # The first legacy interleaver permutation for N_CBPS=48.
    coded = symbol.real[(np.arange(48) % 16) * 3 + np.arange(48) // 16]
    states = np.arange(64)[:, None]
    inputs = np.arange(2)
    registers = (states << 1) | inputs
    signs = np.stack([
        np.vectorize(lambda word: 2 * (int(word & mask).bit_count() % 2) - 1)(registers)
        for mask in (0o155, 0o117)
    ], axis=-1)
    successors = np.arange(64)
    predecessors = np.stack((successors >> 1, (successors >> 1) + 32))
    bits = successors & 1
    metrics = np.full(64, -np.inf)
    metrics[0] = 0
    history = []
    for pair in coded.reshape(-1, 2):
        paths = metrics[predecessors] + signs[predecessors, bits] @ pair
        winners = np.argmax(paths, axis=0)
        history.append(predecessors[winners, successors])
        metrics = paths[winners, successors]
    state = int(np.argmax(metrics))
    result = []
    for step in history[::-1]:
        result.append(state & 1)
        state = step[state]
    result = result[::-1]
    rate = tuple(result[:4])
    rates = {(1, 1, 0, 1): 6, (1, 1, 1, 1): 9, (0, 1, 0, 1): 12,
             (0, 1, 1, 1): 18, (1, 0, 0, 1): 24, (1, 0, 1, 1): 36,
             (0, 0, 0, 1): 48, (0, 0, 1, 1): 54}
    length = sum(bit << index for index, bit in enumerate(result[5:17]))
    if rate not in rates or result[4] or sum(result[:18]) % 2:
        return None
    if not length or any(result[18:]):
        return None
    return rates[rate], length


def hardware(receiver_type, uri, channels, samples):
    verified = 0
    for channel_number in channels:
        frequency = (2407 + 5 * channel_number) * 1_000_000
        receiver = new_receiver(receiver_type, pluto_uri=uri, frequency=frequency)
        sink = monitor(receiver, samples)
        start = time.monotonic()
        receiver.run()
        elapsed = time.monotonic() - start
        tags = frame_tags(sink)
        vectors = np.asarray(sink.data()).reshape(-1, 48)

        def valid_signal(tag):
            symbol = vectors[tag.offset]
            decisions = np.where(symbol.real >= 0, 1, -1)
            evm = 100 * np.sqrt(np.mean(np.abs(symbol - decisions)**2))
            decoded = decode_signal(symbol)
            # Pair the header checks with a constellation check.
            if decoded and evm < 50:
                cfo = pmt.to_double(tag.value) * RATE / (2 * np.pi)
                return (*decoded, evm, cfo)
            return None

        headers = [result for tag in tags if (result := valid_signal(tag))]
        verified += len(headers)
        print(f"Pluto channel {channel_number} ({frequency / 1e6:.0f} MHz): "
              f"{samples:,} IQ samples in {elapsed:.2f} s, {len(tags)} frame starts, "
              f"{len(vectors):,} equalized vectors, {len(headers)} verified SIGNAL headers")
        for rate, length, evm, cfo in sorted(headers, key=lambda header: header[2])[:5]:
            print(f"  {rate} Mb/s, {length} bytes, {evm:.1f}% BPSK RMS EVM, CFO {cfo:+.0f} Hz")

    if not verified:
        raise SystemExit("No valid legacy SIGNAL header was observed in this capture.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pluto-uri", help="Run the live test with this IIO context URI")
    parser.add_argument("--channels", type=int, nargs="+", default=[1, 6, 11])
    parser.add_argument("--samples", type=int, default=4_000_000)
    args = parser.parse_args()
    if any(channel not in range(1, 14) for channel in args.channels) or args.samples <= 0:
        parser.error("Use channels 1–13 and a positive sample count.")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt5 import Qt

    app = Qt.QApplication([])
    with tempfile.TemporaryDirectory(prefix="cdig-receiver-") as build:
        subprocess.run(["grcc", "-o", build, str(FLOWGRAPH)], check=True)
        sys.path.insert(0, build)
        receiver_type = importlib.import_module("CDIG_full").CDIG_full
        if args.pluto_uri:
            hardware(receiver_type, args.pluto_uri, args.channels, args.samples)
        else:
            synthetic(receiver_type)
    app.quit()


if __name__ == "__main__":
    main()
