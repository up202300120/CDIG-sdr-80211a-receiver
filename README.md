# IEEE 802.11a OFDM Receiver Using Software-Defined Radio (SDR)

Implementation of an IEEE 802.11a wireless LAN receiver in GNU Radio, built for the
Digital Communications (CDIG) course.

Authors: Ayrton da Cruz & Jorge Antunes

---

## 1. Overview

This project implements the receive chain of an IEEE 802.11a OFDM physical layer on a
software-defined radio platform (ADALM-Pluto). The work follows the receiver
architecture described by Bloessl et al. [1] and is developed week by week, starting
from the physical-layer fundamentals and building up the synchronization chain.

The flowgraph currently contains the radio front end, the frame-detection
(**Sync Short**) and symbol-alignment (**Sync Long**) stages, and the
stream-to-vector / FFT front end. Channel estimation, SIGNAL decoding, demapping and
FEC decoding are not implemented yet.

---

## 2. Objectives

- Understand the IEEE 802.11a physical layer and OFDM transmission.
- Study the main stages of an IEEE 802.11a receiver.
- Implement and evaluate the receiver signal-processing blocks:
  frame detection, coarse frequency correction, symbol alignment, fine frequency
  correction, cyclic-prefix removal and FFT.
- Validate the receiver against the reference architecture and, where possible,
  over the air.

---

## 3. Repository Layout

```
.
├── src/
│   └── CDIG.grc                  # GNU Radio Companion flowgraph (main artifact)
├── doc/
│   ├── BASE WEEK1.pdf            # Week 1 notes: 802.11a PHY basics, tags, STF detection
│   ├── Week_4____OFDM_Sync_long-1.pdf  # Week 4 report: LTF alignment, stream to vector
│   ├── sync_short_block_guide.pdf      # Guide to the Sync Short prototype
│   └── sync_long_explained.pdf         # Guide to the Sync Long block
└── README.md
```

`src/CDIG.grc` is a GNU Radio Companion 3.10.12 hierarchical flowgraph (`id: CDIG`,
`generate_options: qt_gui`, Python output). The two synchronization stages are
**Embedded Python Blocks**; the remaining DSP is built from standard GNU Radio blocks.

---

## 4. Requirements

| Component | Version / notes |
|---|---|
| GNU Radio (Companion) | 3.10.12 (`grc_version: 3.10.12.0` in the flowgraph) |
| `gr-iio` | Required by the `IIO PlutoSDR Source` block |
| ADALM-Pluto | Or another source; the flowgraph expects an `fc32` stream |
| Python 3 + NumPy | Used by the two embedded Python blocks |
| PMT | Stream tags (`wifi_start`) |

---

## 5. How to Run

1. Install GNU Radio 3.10 and `gr-iio`, and connect the PlutoSDR.
2. Open `src/CDIG.grc` in GNU Radio Companion.
3. Check the source parameters (see §7) — in particular the sample rate.
4. Generate/execute the flowgraph (`F6`).

Note: the current flowgraph has **no sink connected after the FFT**, so running it
produces no visible output. It can be executed to validate the Python generation and
the block scheduling, but the signal chain currently stops at `fft_vxx_0`.

---

## 6. Flowgraph Architecture

### 6.1 Signal chain

```
PlutoSDR source (fc32, 2.4 GHz)
   │
   │  power branch
   ├──► complex_to_mag_squared ──► fir_filter_fff ────────────────┐
   │                                                             ▼
   │                                                          divide [1]
   │                                                             ▲
   │  autocorrelation branch                    complex_to_mag ───┤
   ├──► delay (16) ──► multiply ──► fir_filter_ccc ──┘            │
   │        ▲             │            │                          │
   │        └─────────────┘            │                          │
   │      (same source)                │                          │
   │                                   ├──► Sync Short [1]  (autocorr)
   │                                   └──► divide [0]      (|autocorr|)
   │                                                             │
   └──► Sync Short [0]  (original IQ)                            │
                    ▲                                            │
                    └──────────── divide out ──► Sync Short [2] ─┘

Sync Short out0 ──┬──────────────────────────────► Sync Long [1]
                  └──► delay (240) ───────────────► Sync Long [0]

Sync Long out0 ──► stream_to_vector (2) ──► FFT (64) ──► (unconnected)
```

### 6.2 Blocks

| Block (GRC name) | Type | Role |
|---|---|---|
| `iio_pluto_source_0` | IIO PlutoSDR Source | RF front end, `fc32` output |
| `blocks_delay_0` | Delay (16, complex) | 16-sample delay for the STF repetition period |
| `blocks_multiply_xx_0` | Multiply (complex, 2 in) | Products of the signal with its 16-sample-delayed copy |
| `fir_filter_xxx_0` | FIR filter (ccc) | Moving-sum / correlation filter over the autocorrelation branch |
| `blocks_complex_to_mag_0` | Complex to Mag | Magnitude of the autocorrelation |
| `blocks_complex_to_mag_squared_0` | Complex to Mag² | Instantaneous signal power |
| `fir_filter_xxx_0_0` | FIR filter (fff) | Moving-average power estimate |
| `blocks_divide_xx_0` | Divide (float, 2 in) | Normalized correlation = \|autocorr\| / power |
| `epy_block_0` | Embedded Python — **OFDM Sync Short** | STF detection, coarse CFO, sample replay |
| `blocks_delay_1` | Delay (240, complex) | Delayed copy of the coarsely corrected stream for Sync Long |
| `epy_block_1` | Embedded Python — **OFDM Sync Long** | LTF matched filtering, fine CFO, CP removal |
| `blocks_stream_to_vector_0` | Stream to Vector (2) | Groups samples into vectors |
| `fft_vxx_0` | FFT (64, forward, shift) | OFDM demodulation to the frequency domain |

### 6.3 Sync Short (`epy_block_0`)

Embedded Python block (`gr.basic_block`) that detects the start of a frame from the
periodic Short Training Field.

- **Inputs:** 0 = original IQ, 1 = complex autocorrelation, 2 = normalized correlation (float).
- **Output:** 0 = IQ samples with coarse frequency correction applied.
- **Parameters:** `threshold = 0.8`, `plateau_length = 3`, `max_frame_samples = 43200`,
  `buffer_size = 256`.
- **States:**
  - `SEARCH` — every sample is pushed into a 256-sample circular buffer; the
    normalized correlation is compared with `threshold`, and three consecutive
    samples above it confirm the STF.
  - `COPY` — the coarse offset is estimated as `Δω = angle(autocorrelation) / 16`,
    the buffered samples are replayed, and every output sample is corrected with
    `y[m] = x[m] · exp(-j·Δω·m)`. A `wifi_start` tag carrying the estimated offset is
    attached at the start of the replay.
- Copying stops after `max_frame_samples` (43 200) samples, which is a safety limit
  and not the real packet length; the block then returns to `SEARCH`.

The normalized correlation makes detection independent of the received amplitude, so
a fixed threshold works across gain settings.

### 6.4 Sync Long (`epy_block_1`)

Embedded Python block that aligns the stream to the Long Training Field and removes
the residual (fine) frequency error.

- **Inputs:** 0 = stream used for the matched-filter search, 1 = delayed stream used
  for the output samples.
- **Output:** 0 = aligned IQ, `wifi_start` tag carrying `short_cfo - fine_cfo`.
- **Matched filter:** a hard-coded 64-sample time-domain LTF reference (`LONG`, stored
  reversed for GNU Radio's FIR convention) is correlated with each candidate position
  over a 320-sample search window (`sync_length = 320`).
- **Peak pairing:** the four strongest correlations are kept, and a pair separated by
  63, 64 or 65 samples is accepted (64 preferred). The earliest peak of the pair
  becomes `frame_start`.
- **Fine CFO:** `fine_cfo = angle(C1 · conj(C2)) / Δ`, where `C1`, `C2` are the two
  correlation values and `Δ` their sample separation; applied as
  `exp(+j·offset·fine_cfo)`.
- **Output formatting:** the two 64-sample LTF symbols from `frame_start` are
  forwarded (128 samples), then the 16-sample cyclic prefix is discarded from each
  subsequent 80-sample OFDM symbol, leaving the 64 useful samples for the FFT.
- **States:** `SYNC` (search) → `COPY` (correct and decimate the CP) → `RESET`
  (re-align to a 64-sample boundary) → `SYNC`; `WAIT` is entered when the LTF is not
  found and exits on the next `wifi_start` tag.

### 6.5 Stream to Vector and FFT

`stream_to_vector` groups the aligned samples and `fft_vxx` (size 64, forward,
`shift = True`) converts each OFDM symbol to the frequency domain. In the IEEE 802.11a
numerology this is the 64-point FFT whose 52 useful subcarriers (48 data + 4 pilots)
carry the signal; DC and the band edges are unused. The FFT output is not yet
connected to a consumer.

--

## 9. Implementation Status

| Stage | Status |
|---|---|
| RF front end (PlutoSDR) | Configured in the flowgraph |
| STF frame detection + coarse CFO (Sync Short) | Prototype implemented (embedded Python) |
| LTF symbol alignment + fine CFO + CP removal (Sync Long) | Implemented (embedded Python) |
| Stream to vector / 64-point FFT | Wired, vector length to be corrected |
| Channel estimation / equalization | Not implemented |
| SIGNAL field decoding (rate, length) | Not implemented |
| Data demapping, deinterleaving, Viterbi decoding | Not implemented |
| GUI sinks / measurements (BER, EVM) | Not implemented |

---

## 10. Documentation

| File | Content |
|---|---|
| `doc/BASE WEEK1.pdf` | Week 1 notes: 802.11a OFDM numerology, CP and preamble structure, the tag system, STF autocorrelation-based frame detection and the power normalization branch. |
| `doc/Week_4____OFDM_Sync_long-1.pdf` | Week 4 report: matched filtering with the known LTS (Eq. 6), first data symbol position (Eq. 7), and the stream-to-vector role before the FFT. |
| `doc/sync_short_block_guide.pdf` | Walkthrough of the Sync Short embedded Python prototype: inputs, SEARCH/DETECT/COPY states, correction equation, and its limitations. |
| `doc/sync_long_explained.pdf` | Walkthrough of the Sync Long block: position in the packet, matched-filter peak pairing, fine CFO estimation, the two-input structure, output formatting and state machine. |

---

## 12. References

[1] B. Bloessl, M. Segata, C. Sommer, and F. Dressler, "An IEEE 802.11a/g/p OFDM
Receiver for GNU Radio," in *Proceedings of the 2nd Workshop on Software Radio
Implementation Forum (SRIF)*, Hong Kong, 2013.

Reference implementation: <https://github.com/bastibl/gr-ieee802-11> (branch
`maint-3.10`), used as the model for the Sync Long block (`lib/sync_long.cc`).

---
