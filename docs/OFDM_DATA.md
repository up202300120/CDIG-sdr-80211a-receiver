# OFDM DATA Decoding

## 1. Overview

The OFDM DATA stage recovers the PSDU (PLCP Service Data Unit) carried
by the DATA field of an IEEE 802.11a frame. It follows OFDM SIGNAL
decoding, which provides the frame length and transmission encoding
required to process the payload.

In this codebase, the DATA processing path is implemented primarily in
`lib/decode_mac.cc`. The block receives the 48 data-subcarrier decisions
produced by the frame equalizer, together with the `frame bytes` and
`encoding` tags.

## 2. Processing pipeline

For each received frame, `decode_mac` performs the following operations:

1.  **Frame configuration:** reads the `frame bytes` and `encoding` tags
    and derives the OFDM and frame parameters.
2.  **Symbol collection:** collects the required number of OFDM DATA
    symbols, with 48 data values per symbol.
3.  **Bit extraction:** extracts `n_bpsc` bits from each received value,
    according to the selected modulation.
4.  **Deinterleaving:** applies the two IEEE 802.11 interleaving
    permutations to each OFDM symbol.
5.  **Convolutional decoding:** passes the deinterleaved bits to the
    Viterbi decoder, using the selected coding rate and puncturing
    configuration.
6.  **Descrambling:** reverses the DATA-field scrambling process and
    reconstructs the SERVICE and PSDU bytes.
7.  **FCS/CRC check:** checks the recovered frame using CRC-32. Frames
    that fail this check are discarded.
8.  **PDU output:** for a frame that passes the CRC check, publishes the
    PSDU without its four-byte FCS, together with metadata identifying
    the IEEE 802.11 link type.

The resulting PDU is then available to downstream processing, including
MAC parsing.

## 3. Main implementation files

  --------------------------------------------------------------------------------------
  File                                               Role
  -------------------------------------------------- -----------------------------------
  `lib/decode_mac.cc`                                Implements the DATA decoding
                                                     pipeline, CRC verification and PDU
                                                     publication.

  `lib/viterbi_decoder/viterbi_decoder.h`            Declares the Viterbi decoder
                                                     interface used by the DATA block.

  `lib/viterbi_decoder/viterbi_decoder_generic.cc`   Provides the generic Viterbi
                                                     decoding implementation.

  `lib/viterbi_decoder/viterbi_decoder_x86.cc`       Provides the architecture-specific
                                                     Viterbi implementation.

  `lib/frame_equalizer_impl.cc`                      Equalizes received OFDM symbols,
                                                     decodes SIGNAL information and
                                                     supplies the DATA values and frame
                                                     tags to the next stage.
  --------------------------------------------------------------------------------------

The Viterbi decoder and much of the DATA processing code are inherited
from the original `gr-ieee802-11` codebase. Their presence and use are
documented here as part of the receiver pipeline; this document does not
claim that these existing algorithms were newly implemented for the CDIG
SDR project.

## 4. Loopback validation

The existing GNU Radio flowgraph `examples/wifi_loopback.grc` was
generated and executed successfully in GNU Radio Companion 3.10.12.0.

During the run, the receiver repeatedly reported decoded MAC DATA
frames. The observed output included:

-   frame length: 34 bytes;
-   frame control: `00 08` (DATA);
-   consecutive sequence numbers, including 906, 907 and 908;
-   the three MAC address fields;
-   instantaneous frame error rate (`FER`): 0;
-   payload display: `xxxxxxxxxx` (10 bytes).

The flowgraph completed with `>>> Done`.

These observations provide an end-to-end loopback check that the
simulated transmission was received and that DATA decoding and
subsequent MAC parsing produced valid frame output in this test
configuration. The CRC check in `decode_mac` is performed before a PDU
is published.

## 5. Scope and limitations

This validation was performed using the repository's loopback
simulation. It does not, by itself, demonstrate performance with
over-the-air Wi-Fi captures or hardware radio reception.

The repository's CTest configuration reported zero registered tests at
the time of this validation. Therefore, the loopback execution is
recorded as an integration-level manual test, not as an automated CTest
test.

## 6. Reproduction

From the repository root:

1.  Open `examples/wifi_loopback.grc` in GNU Radio Companion.
2.  Generate the flowgraph.
3.  Run the generated flowgraph.
4.  Inspect the console for decoded DATA frames, their sequence numbers,
    MAC fields and FER output.
5.  Stop the flowgraph after collecting the required observations.

Build the project with:

``` bash
cmake --build build -j"$(nproc)"
```
