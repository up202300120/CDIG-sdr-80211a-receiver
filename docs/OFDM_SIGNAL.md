# OFDM Decode SIGNAL — IEEE 802.11a

## 1. Overview

The OFDM Decode SIGNAL component is responsible for decoding and interpreting the SIGNAL field of an IEEE 802.11a frame.

The SIGNAL field contains the information required to process the subsequent DATA field. In particular, it provides:

- **RATE:** identifies the transmission rate and the modulation and coding scheme;
- **LENGTH:** specifies the DATA field length in bytes;
- **PARITY:** provides an integrity check over the first 17 bits;
- **TAIL:** six termination bits used to return the convolutional encoder to the zero state.

The SIGNAL field uses BPSK modulation and a rate-1/2 convolutional code. It is transmitted over 48 data subcarriers, resulting in 48 coded bits.

The objective of this implementation is to recover the original 24 SIGNAL bits and extract the parameters required for subsequent DATA field decoding.

## 2. Processing Pipeline

The implementation follows these processing stages:

1. Reception of the 48 coded SIGNAL bits.
2. Deinterleaving of the 48 bits.
3. Convolutional decoding using the Viterbi algorithm.
4. Recovery of the original 24 bits.
5. Extraction of the RATE and LENGTH fields.
6. Validation of the parity bit, reserved bit and tail bits.
7. Determination of the parameters required to process the DATA field.

### Functional Diagram

```text
48 Received Coded Bits
          |
          v
     Deinterleaving
          |
          v
     Viterbi Decoder
          |
          v
  24 Decoded SIGNAL Bits
          |
          v
      SIGNAL Parser
          |
          +---- RATE
          +---- LENGTH
          +---- Field Validation
          |
          v
 Parameters for OFDM DATA
```

## 3. Deinterleaving

Before Viterbi decoding, the 48 received bits must be reordered.

The IEEE 802.11a interleaving operation distributes coded bits across different OFDM subcarriers. This reduces the impact of consecutive errors caused by unfavorable channel conditions.

At the receiver, the inverse operation, known as deinterleaving, restores the original bit ordering.

The implementation uses an index mapping to recover the original sequence:

```cpp
for (int i = 0; i < 48; i++) {
    d_deinterleaved[i] = rx_bits[interleaver_pattern[i]];
}
```

The `interleaver_pattern` array defines the correspondence between the received bit indices and the reordered bit indices.

The output of this stage is a 48-bit vector ready for convolutional decoding.

## 4. Viterbi Decoder

### 4.1. Operating Principle

The SIGNAL field uses a rate-1/2 convolutional code.

This means that each input bit generates two output bits. Therefore, the original 24 bits are represented by 48 coded bits.

To recover the original sequence, a decoder based on the Viterbi algorithm was implemented.

The algorithm searches for the most likely path through the convolutional code trellis, selecting the sequence of states with the lowest accumulated distance from the received bits.

### 4.2. Encoder Parameters

The implementation uses the following parameters:

- Number of states: 64;
- Decoded sequence length: 24 bits;
- Number of coded bits: 48;
- Coding rate: 1/2;
- Generator polynomials:
  - G0 = 0155 (octal);
  - G1 = 0117 (octal).

Each trellis transition represents a possible binary input and produces two coded output bits.

### 4.3. Distance Metric

The implementation uses Hamming distance to evaluate the difference between the received bits and the expected output bits for each transition.

For each possible state, the algorithm calculates the accumulated metric and retains the path with the lowest cost.

The corresponding decisions are stored for subsequent reconstruction of the original sequence.

### 4.4. Traceback

After processing the 48 received bits, the algorithm performs traceback to recover the 24 decoded bits.

The traceback starts from the final zero state, taking into account the six tail bits that terminate the convolutional encoder.

The resulting 24-bit sequence is then passed to the SIGNAL parser.

## 5. SIGNAL Field Parsing

After Viterbi decoding, the 24 recovered bits are processed by the following function:

```cpp
bool parse_signal_info(
    const uint8_t* decoded_bits,
    signal_info& info
);
```

The `signal_info` structure stores the extracted parameters:

```cpp
struct signal_info {
    uint8_t rate_field;
    uint16_t length_bytes;
    unsigned int encoding;
    unsigned int data_rate_mbps;
    unsigned int n_dbps;
};
```

### 5.1. Bit Field Structure

The SIGNAL field consists of 24 bits:

| Bits | Field | Description |
|---|---|---|
| 0–3 | RATE | Transmission rate identifier |
| 4 | Reserved | Reserved bit, required to be zero |
| 5–16 | LENGTH | DATA field length in bytes |
| 17 | PARITY | Parity bit |
| 18–23 | TAIL | Six termination bits |

### 5.2. Parity Validation

The PARITY bit is used to check the consistency of the first 17 bits of the SIGNAL field.

The implementation calculates the XOR of bits 0 through 16 and compares the result with bit 17.

If the values do not match, the SIGNAL field is considered invalid.

### 5.3. Reserved and TAIL Bit Validation

In addition to parity validation, the implementation checks:

- The reserved bit at position 4 must be zero.
- The six tail bits at positions 18 through 23 must be zero.

These checks help reject SIGNAL fields that do not comply with the expected structure.

## 6. RATE Field Interpretation

The RATE field identifies the transmission rate, modulation scheme and coding rate used in the DATA field.

The implementation supports the eight transmission modes defined by IEEE 802.11a.

| RATE | Modulation | Coding Rate | Data Rate | N_DBPS |
|---|---|---|---:|---:|
| 0xD | BPSK | 1/2 | 6 Mbps | 24 |
| 0xF | BPSK | 3/4 | 9 Mbps | 36 |
| 0x5 | QPSK | 1/2 | 12 Mbps | 48 |
| 0x7 | QPSK | 3/4 | 18 Mbps | 72 |
| 0x9 | 16-QAM | 1/2 | 24 Mbps | 96 |
| 0xB | 16-QAM | 3/4 | 36 Mbps | 144 |
| 0x1 | 64-QAM | 2/3 | 48 Mbps | 192 |
| 0x3 | 64-QAM | 3/4 | 54 Mbps | 216 |

The `N_DBPS` parameter represents the number of data bits carried by each OFDM symbol.

The extracted RATE information is used to configure the subsequent DATA decoding process.

## 7. Integration into the Frame Equalizer

The SIGNAL decoder was integrated into the `frame_equalizer` block.

The `decode_signal_field()` function performs the operations required to recover and interpret the SIGNAL field.

After extracting the SIGNAL parameters, the following internal variables are updated:

- `d_frame_bytes`: DATA field length in bytes;
- `d_frame_encoding`: modulation and coding scheme identifier;
- `d_frame_symbols`: number of OFDM symbols required to carry the DATA field.

The number of OFDM symbols is calculated using:

\[
N_{SYM} =
\left\lceil
\frac{16 + 8L + 6}{N_{DBPS}}
\right\rceil
\]

Where:

- \(L\) represents the DATA field length in bytes;
- \(N_{DBPS}\) represents the number of data bits per OFDM symbol;
- 16 represents the SERVICE bits;
- 6 represents the TAIL bits.

The ceiling operation ensures that the number of OFDM symbols is sufficient to carry all DATA bits.

The resulting information is used by the subsequent DATA field processing stages.

## 8. Implementation Files

The main files associated with this implementation are:

| File | Responsibility |
|---|---|
| `lib/viterbi_decoder/signal_viterbi_decoder.h` | Decoder structures and function declarations |
| `lib/viterbi_decoder/signal_viterbi_decoder.cc` | Viterbi algorithm and SIGNAL parser implementation |
| `lib/frame_equalizer_impl.cc` | Integration of SIGNAL processing into the Frame Equalizer |
| `lib/frame_equalizer_impl.h` | Frame Equalizer declarations and organization |
| `lib/CMakeLists.txt` | Inclusion of the new source files in the build |
| `tests/ofdm_signal/test_signal_integration.cpp` | Independent SIGNAL decoding and parsing test |

## 9. Build and Testing

The library was successfully built using the following commands:

```bash
cmake -S . -B build
cmake --build build --target gnuradio-ieee802_11 -j$(nproc)
```

The build completed successfully:

```text
[100%] Built target gnuradio-ieee802_11
```

### 9.1. SIGNAL Integration Test

An independent test was developed to verify the decoding of all eight supported RATE modes.

To execute the test:

```bash
./build/test_signal_integration
```

The following results were obtained:

```text
=== OFDM SIGNAL INTEGRATION TEST ===

PASS: RATE=13, 6 Mbit/s, LENGTH=100 bytes
PASS: RATE=15, 9 Mbit/s, LENGTH=100 bytes
PASS: RATE=5, 12 Mbit/s, LENGTH=100 bytes
PASS: RATE=7, 18 Mbit/s, LENGTH=100 bytes
PASS: RATE=9, 24 Mbit/s, LENGTH=100 bytes
PASS: RATE=11, 36 Mbit/s, LENGTH=100 bytes
PASS: RATE=1, 48 Mbit/s, LENGTH=100 bytes
PASS: RATE=3, 54 Mbit/s, LENGTH=100 bytes

Result: 8/8 tests passed.
OVERALL: PASS
```

The results demonstrate that all eight RATE modes were correctly recovered and interpreted in the test scenarios.

The following additional command was also executed:

```bash
git diff --check
```

No whitespace errors were reported.

## 10. Limitations and Future Work

Although the independent tests produced positive results, it is important to distinguish functional validation from validation using real received signals.

The `test_signal_integration` test uses internally constructed vectors. Therefore, the results confirm the operation of the tested processing stages, but do not independently demonstrate successful decoding of a SIGNAL field extracted from a real Wi-Fi capture.

The next development stages are:

1. Implement OFDM DATA field decoding.
2. Develop the data demapping, deinterleaving and Viterbi decoding stages.
3. Implement descrambling.
4. Integrate MAC decoding.
5. Perform integration tests using real IEEE 802.11a signals or captures.
6. Validate the complete receiver.

## 11. Implementation Status

The SIGNAL processing stage has been implemented and passed all eight independent tests corresponding to the supported RATE modes.

The GNU Radio library also compiled successfully.

This implementation provides the foundation for the next development stage: OFDM DATA decoding and recovery of the information carried by IEEE 802.11a frames.
