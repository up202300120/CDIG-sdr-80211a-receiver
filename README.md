# IEEE 802.11a OFDM Receiver Using Software-Defined Radio (SDR)

Implementation and study of an IEEE 802.11a OFDM receiver using GNU Radio and Software-Defined Radio (SDR), developed in the context of the Digital Communications (CDIG) course.

**Authors:** Ayrton da Cruz & Jorge Antunes

---

## 1. Project Overview

This project focuses on the development and study of an IEEE 802.11a wireless LAN receiver using GNU Radio.

The repository contains the original CDIG receiver flowgraph and an integrated IEEE 802.11 processing module. The work covers the main stages of an OFDM receiver, from signal synchronization and frequency-domain processing to DATA decoding and MAC frame parsing.

The development is based on the receiver architecture and implementation of Bloessl et al. [1]. The existing codebase was studied, integrated and documented, with particular attention to the OFDM SIGNAL, OFDM DATA and MAC processing stages.

The project is developed using GNU Radio 3.10 and supports simulation-based validation through GNU Radio flowgraphs.

### Main development areas

- OFDM synchronization: Short Training Field (STF) detection and Long Training Field (LTF) alignment.
- OFDM SIGNAL decoding: recovery and interpretation of transmission parameters.
- OFDM DATA decoding: recovery of the transmitted payload.
- MAC processing: construction, interpretation and parsing of IEEE 802.11 frames.
- GNU Radio integration: C++ implementations, Python bindings and GNU Radio Companion block definitions.

---

## 2. Project Objectives

The main objectives are:

- Understand the IEEE 802.11a physical layer and OFDM transmission.
- Study the architecture and operation of an IEEE 802.11a receiver.
- Implement, integrate and evaluate receiver processing stages.
- Understand the relationship between the physical layer and the MAC layer.
- Validate the processing chain using simulated Wi-Fi signals.
- Document the implementation and the limitations identified during development.

---

## 3. Receiver Architecture

The receiver processing can be divided into the following functional stages:

```text
          Received IQ Samples
                  |
                  v
          RF Front End
                  |
                  v
          OFDM Synchronization
                  |
          +-------+-------+
          |               |
          v               v
      Sync Short       Sync Long
          |               |
          +-------+-------+
                  |
                  v
             FFT (64)
                  |
                  v
          Frame Equalization
                  |
                  v
          OFDM SIGNAL Decoding
                  |
          +-------+-------+
          |               |
          v               v
       RATE/LENGTH     Validation
          |
          v
          OFDM DATA Decoding
          |
          v
       Deinterleaving
          |
          v
      Viterbi Decoding
          |
          v
       Descrambling
          |
          v
        CRC-32 Check
          |
          v
        MAC Processing
          |
          v
      MAC Frame Parsing
          |
          v
       Recovered Data
```

This diagram represents the functional processing stages documented in the repository. It does not imply that every stage is already connected to the original `src/CDIG` flowgraph.

---

## 4. Repository Structure

The repository is organized into the following main directories:

```text
.
├── README.md
│
├── src/
│   ├── CDIG.py
│   ├── CDIG_corrected.grc
│   └── CDIG_epy_block_*.py
│
├── doc/
│   ├── BASE WEEK1.pdf
│   ├── OFDM Sync Long Code and Theory Guide.pdf
│   ├── ofdm_equalizer_explained.pdf
│   └── sync_short_block_guide.pdf
│
├── include/
│   └── ieee802_11/
│
├── lib/
│   ├── decode_mac.cc
│   ├── parse_mac.cc
│   ├── mac.cc
│   ├── frame_equalizer_impl.cc
│   └── viterbi_decoder/
│
├── python/
│   └── bindings/
│
├── grc/
│   └── ieee802_11_*.block.yml
│
├── docs/
│   ├── OFDM_SIGNAL.md
│   ├── OFDM_DATA.md
│   └── MAC_LAYER.md
│
├── examples/
│   ├── wifi_loopback.grc
│   ├── wifi_loopback.py
│   ├── wifi_rx.grc
│   ├── wifi_tx.grc
│   └── wifi_transceiver.grc
│
├── CMakeLists.txt
└── MANIFEST.yml
```

### Directory description

| Directory | Description |
|---|---|
| `src/` | Original CDIG receiver flowgraph and Embedded Python Blocks. |
| `doc/` | Course reports and guides related to the synchronization stages. |
| `include/` | Public C++ interfaces and header files for the IEEE 802.11 module. |
| `lib/` | C++ implementations of the physical-layer and MAC processing blocks. |
| `python/` | Python bindings exposing the C++ blocks to GNU Radio. |
| `grc/` | GNU Radio Companion block definitions. |
| `docs/` | Technical documentation for SIGNAL, DATA and MAC processing. |
| `examples/` | GNU Radio examples, including the Wi-Fi loopback flowgraph. |

---

## 5. Main Processing Blocks

### 5.1 OFDM Synchronization

The original CDIG flowgraph includes two synchronization stages implemented using Embedded Python Blocks.

**Sync Short**

Responsible for detecting the beginning of a frame using the periodic Short Training Field.

Main operations:

- Autocorrelation-based frame detection.
- Coarse carrier frequency offset estimation.
- Coarse frequency correction.
- Detection of the beginning of the received frame.

**Sync Long**

Responsible for aligning the received signal using the Long Training Field.

Main operations:

- Matched filtering using the known LTF sequence.
- Identification of the LTF correlation peaks.
- Fine carrier frequency offset estimation.
- Cyclic prefix removal.
- OFDM symbol alignment.

The synchronized samples are subsequently processed by the 64-point FFT.

### 5.2 OFDM SIGNAL Decoding

The SIGNAL field contains the information required to decode the subsequent DATA field.

The implementation recovers the original 24 SIGNAL bits from the 48 received coded bits.

The processing stages include:

1. Deinterleaving of the received bits.
2. Convolutional decoding using the Viterbi algorithm.
3. Recovery of the 24 SIGNAL bits.
4. Extraction of RATE and LENGTH.
5. Validation of the reserved bit, parity and tail bits.
6. Calculation of the parameters required for DATA decoding.

The implementation supports the eight IEEE 802.11a transmission modes, from 6 Mbps to 54 Mbps.

The SIGNAL processing is integrated into the Frame Equalizer.

An independent validation covering all eight RATE modes was documented, with **8 out of 8 test cases passing**.

Further implementation details are available in:

`docs/OFDM_SIGNAL.md`

### 5.3 OFDM DATA Decoding

The DATA stage recovers the PSDU transmitted in the IEEE 802.11a frame.

The implementation uses the frame parameters obtained during SIGNAL decoding.

The processing includes:

1. Reading the frame length and encoding information.
2. Collecting the required OFDM DATA symbols.
3. Extracting bits according to the selected modulation.
4. Deinterleaving.
5. Convolutional decoding using the Viterbi algorithm and the corresponding puncturing configuration.
6. Descrambling.
7. CRC-32 verification.
8. Publication of the recovered PSDU as a GNU Radio PDU.

Frames that fail the CRC verification are discarded.

The implementation is primarily located in:

- `lib/decode_mac.cc`
- `lib/viterbi_decoder/`
- `lib/frame_equalizer_impl.cc`

Further details are available in:

`docs/OFDM_DATA.md`

### 5.4 MAC Layer Processing

The MAC layer handles IEEE 802.11 frame construction and parsing.

The main implementation files are:

- `lib/mac.cc`
- `lib/parse_mac.cc`

The MAC functionality includes two main processing paths.

**MAC frame construction**

The MAC block receives application data and constructs a DATA frame containing:

- Frame Control.
- Duration.
- Destination MAC address.
- Source MAC address.
- BSS address.
- Sequence Control.
- Payload.
- Frame Check Sequence (FCS).

The FCS is calculated using CRC-32.

**MAC frame parsing**

The parser receives decoded PDUs and extracts relevant MAC information.

The parsing functionality includes:

- Frame type identification.
- Management, Control and DATA frame classification.
- Subtype identification.
- MAC address extraction.
- Sequence number extraction.
- Payload inspection.
- PDU metadata generation.

The implementation includes selected Control-frame subtype handling. It does not claim complete decoding of every optional MAC header field or every Control-frame format.

Further details and identified limitations are available in:

`docs/MAC_LAYER.md`

---

## 6. GNU Radio Integration

The IEEE 802.11 processing blocks are integrated into GNU Radio through:

- C++ block implementations.
- Public C++ interfaces.
- Python bindings.
- GNU Radio Companion block definitions.

The `python/bindings/` directory provides the interfaces required to expose the C++ implementations to Python.

The `grc/` directory contains the corresponding `.block.yml` definitions, allowing the blocks to be discovered and used in GNU Radio Companion.

The project uses CMake to configure and build the GNU Radio module.

---

## 7. Build Requirements

The main development environment uses:

| Component | Version / Notes |
|---|---|
| Operating System | Ubuntu Linux |
| GNU Radio | 3.10 |
| GNU Radio Companion | 3.10.12.0 |
| CMake | Required for project configuration |
| C++ Compiler | C++ compiler compatible with the project |
| Python | Python 3 |
| NumPy | Required by the original Embedded Python Blocks |
| gr-iio | Required for the ADALM-Pluto source in the original CDIG flowgraph |
| ADALM-Pluto | Optional hardware for radio-based experiments |

---

## 8. Building the Project

From the repository root, configure the project:

```bash
cmake -S . -B build
```

Build the GNU Radio module:

```bash
cmake --build build -j$(nproc)
```

The project was successfully configured and compiled in the development environment.

The build reached:

```text
[100%] Built target ieee802_11_python
```

This confirms successful compilation of the GNU Radio C++ library and Python bindings in the tested environment.

---

## 9. Examples and Validation

### 9.1 Original CDIG Flowgraph

The original flowgraph is available in:

```text
src/CDIG_corrected.grc
```

It contains the radio front end, synchronization stages, stream-to-vector processing and FFT.

The flowgraph can be opened using GNU Radio Companion 3.10.12.0.

The original flowgraph and the integrated processing module are maintained as related parts of the project. The complete SIGNAL-to-MAC processing chain is not yet demonstrated as a single connected hardware receiver in this flowgraph.

### 9.2 Wi-Fi Loopback Example

The repository includes:

```text
examples/wifi_loopback.grc
```

This flowgraph provides a simulation-based environment for validating the transmission and reception of Wi-Fi frames.

The loopback execution was performed successfully in GNU Radio Companion 3.10.12.0.

The observed output included:

- Decoded DATA frames.
- Frame length of 34 bytes.
- Frame Control field `00 08`.
- Consecutive sequence numbers.
- MAC address information.
- Instantaneous FER equal to zero during the observed run.
- A recovered payload of 10 bytes (`xxxxxxxxxx`).

The flowgraph completed successfully.

This provides a manual integration-level validation of the simulated DATA decoding and MAC parsing path.

### 9.3 Validation Scope

The validation performed so far includes:

| Component | Validation |
|---|---|
| OFDM SIGNAL | Independent validation of eight RATE modes; 8/8 passed. |
| OFDM DATA | Manual GNU Radio loopback validation. |
| MAC parsing | Manual loopback validation and inspection of decoded frame fields. |
| C++ library | Successful CMake build. |
| Python bindings | Successful compilation. |
| GNU Radio Companion integration | Block definitions and Python bindings integrated. |

The loopback validation uses simulated signals. It does not establish complete over-the-air performance or validation using real Wi-Fi captures.

The repository's CTest configuration reported zero registered tests at the time of the documented validation. Therefore, the loopback result is considered a manual integration test rather than an automated CTest result.

---

## 10. Current Implementation Status

| Processing Stage | Status |
|---|---|
| RF front end | Configured in the original CDIG flowgraph. |
| OFDM Sync Short | Implemented using Embedded Python. |
| OFDM Sync Long | Implemented using Embedded Python. |
| Stream-to-vector / FFT | Present in the original flowgraph. |
| Frame Equalizer | Integrated in the GNU Radio module. |
| OFDM SIGNAL decoding | Implemented and independently validated. |
| OFDM DATA decoding | Integrated and manually validated through loopback. |
| Viterbi decoding | Integrated for SIGNAL and DATA processing. |
| Descrambling | Included in DATA processing. |
| CRC-32 verification | Included in DATA processing. |
| MAC frame construction | Available in the MAC implementation. |
| MAC frame parsing | Integrated and manually validated through loopback. |
| Complete hardware receiver validation | Still pending. |

### Known limitations and future work

The following aspects remain relevant for future development:

- Connect and validate the complete processing chain within the final receiver flowgraph.
- Validate reception using real IEEE 802.11a captures and radio hardware.
- Improve handling of variable-length MAC headers.
- Extend validation of Control-frame formats.
- Develop additional automated tests for the integrated processing blocks.
- Evaluate receiver performance under different channel and signal conditions.

---

## 11. Codebase and References

The project uses the existing GNU Radio IEEE 802.11 implementation as an architectural and code reference.

The integration and documentation work includes analysis, adaptation, validation and integration of the relevant processing blocks into the CDIG project structure.

Existing implementations and algorithms retain their original provenance. The integration of these components does not imply that all underlying source code was newly developed for this project.

### References

[1] B. Bloessl, M. Segata, C. Sommer, and F. Dressler, "An IEEE 802.11a/g/p OFDM Receiver for GNU Radio," in *Proceedings of the 2nd Workshop on Software Radio Implementation Forum (SRIF)*, Hong Kong, 2013.

Original reference implementation:

https://github.com/bastibl/gr-ieee802-11

Branch used as a reference: `maint-3.10`.

---
