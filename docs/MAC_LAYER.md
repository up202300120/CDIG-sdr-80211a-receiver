# MAC Layer: Frame Construction and Parsing

## 1. Overview

The MAC layer connects application messages to the IEEE 802.11
physical-layer processing chain. Its main functions are implemented in:

-   `lib/mac.cc`: constructs outgoing MAC DATA frames and extracts an
    MSDU from an incoming frame.
-   `lib/parse_mac.cc`: parses received MAC frames, reports their
    fields, and adds information to PDU metadata.

The implementation is based on the existing `gr-ieee802-11` code. The
work described here focuses on understanding, reviewing, validating, and
making targeted safety improvements to the existing implementation; it
is not a complete reimplementation of the MAC layer.

## 2. MAC block (`lib/mac.cc`)

The `mac_impl` block uses GNU Radio message ports rather than stream
ports. It registers two output ports, `phy out` and `app out`, and two
input ports, `app in` and `phy in`.

### 2.1 MAC address configuration

The constructor receives three MAC addresses:

-   Source address (`src_mac`): identifies the transmitting station.
-   Destination address (`dst_mac`): identifies the intended receiver.
-   BSS address (`bss_mac`): identifies the Basic Service Set.

The `check_mac()` function verifies that each supplied address contains
exactly six bytes. The constructor rejects an address with a different
size.

### 2.2 Application-to-PHY path

The `app_in()` handler accepts either a PMT symbol or a PDU. It obtains
the payload and checks that its size does not exceed `MAX_PAYLOAD_SIZE`.

It then calls `generate_mac_data_frame()` to construct the MAC frame.
The resulting PSDU is packaged as a PMT blob, accompanied by metadata
containing `crc_included = true`, and published through the `phy out`
message port.

### 2.3 DATA frame construction

`generate_mac_data_frame()` creates a conventional 24-byte MAC header
for a DATA frame:

  ------------------------------------------------------------------------
  Field                                         Size Value or source
  --------------------- ---------------------------- ---------------------
  Frame Control                              2 bytes `0x0008` (DATA frame)

  Duration                                   2 bytes `0x0000`

  Address 1                                  6 bytes Destination MAC
                                                     address

  Address 2                                  6 bytes Source MAC address

  Address 3                                  6 bytes BSS MAC address

  Sequence Control                           2 bytes Sequence number in
                                                     the sequence-number
                                                     field
  ------------------------------------------------------------------------

The sequence number is maintained by `d_seq_nr`. It is placed in the
upper 12 bits of the Sequence Control field, with the fragment-number
bits left at zero, and converted to little-endian representation.

The function appends the MSDU payload and a four-byte Frame Check
Sequence (FCS). Therefore:

\[ L\_{`\mathrm{PSDU}`{=tex}} = 24 + L\_{`\mathrm{MSDU}`{=tex}} + 4 \]

### 2.4 FCS generation

The FCS is calculated with `boost::crc_32_type` over the complete MAC
header and payload:

``` cpp
boost::crc_32_type result;
result.process_bytes(d_psdu, msdu_size + 24);
uint32_t fcs = result.checksum();
```

The resulting 32-bit checksum is copied to the four bytes following the
payload. This allows receiver-side processing to check the integrity of
the received frame.

### 2.5 PHY-to-application path

The `phy_in()` handler receives a PDU from the physical layer. In the
current implementation, it expects the PDU payload to be a PMT blob and
removes the first 24 bytes, treating them as the MAC header. The
remaining bytes are published through `app out` as the MSDU.

**Known limitation:** the current implementation assumes a 24-byte MAC
header and does not determine the header length from the frame type or
subtype. The source itself contains a TODO noting that the frame type
should be checked. It also does not perform a length check before
subtracting 24 from the received blob length. This behaviour was left
unchanged to avoid expanding the scope of the final validation. Handling
variable-length headers and malformed short frames is a possible future
improvement.

## 3. MAC parser (`lib/parse_mac.cc`)

The `parse_mac_impl` block receives PDUs through its message input and
publishes parsed information through its output message port.

The parser checks that the message is a PDU containing a blob. It
obtains the frame length and verifies that at least four bytes are
available before reading the initial Frame Control and Duration fields.

The Frame Control field identifies the frame type. The parser dispatches
the frame to one of three functions:

-   `parse_management()` for Management frames;
-   `parse_control()` for Control frames;
-   `parse_data()` for DATA frames.

Unknown frame types are marked as unknown.

### 3.1 Management and DATA frames

The Management and DATA parsing functions require at least 24 bytes
before interpreting the conventional MAC header. The DATA parser
extracts fields including the subtype, sequence number, and the three
address fields. It also calculates sequence-related information used for
the instantaneous frame error rate (FER) display.

For QoS DATA frames, the parser accounts for a 26-byte header when
displaying the payload. This is a simplified treatment; other optional
MAC header fields can make the actual header length different.

### 3.2 Control frames

`parse_control()` extracts the subtype from the Frame Control field and
identifies the supported control-frame subtype names:

-   Control Wrapper;
-   Block ACK Request;
-   Block ACK;
-   PS Poll;
-   RTS;
-   CTS;
-   ACK;
-   CF-End;
-   CF-End + CF-ACK.

The function checks a minimum length before reading address fields. It
reports the Receiver Address (RA) for the formats handled. It reports
the Transmitter Address (TA) only for the subtypes whose formats contain
that address in the position used by this parser. ACK and CTS contain
only RA in the fields being reported. Control Wrapper is also treated
separately and is not interpreted as containing TA at the normal `addr2`
position.

This parser reports the subtype and selected address fields; it does not
decode all subtype-specific control information, such as the complete
Block ACK control and bitmap fields.

### 3.3 Metadata and diagnostic output

The parser adds decoded information to the PDU metadata dictionary where
applicable. It also prints diagnostic information such as frame type,
subtype, addresses, sequence number, and payload representation.
Printable payload bytes are displayed as ASCII characters; other bytes
are represented by dots.

## 4. Validation performed

The following validation was performed during the project:

1.  The project was rebuilt after the changes to `lib/parse_mac.cc`:

    ``` bash
    cmake --build build -j$(nproc)
    ```

    The build completed successfully, producing the
    `gnuradio-ieee802_11` library and the `ieee802_11_python` module.

2.  The `examples/wifi_loopback.grc` flowgraph was executed in GNU Radio
    Companion 3.10.12.0. The flowgraph generated and received simulated
    Wi-Fi frames without requiring USRP hardware.

3.  The console output showed DATA frames with:

    -   Frame Control `00 08`;
    -   frame length of 34 bytes;
    -   sequential sequence numbers;
    -   the configured MAC addresses;
    -   instantaneous FER equal to zero in the observed output;
    -   the ten-byte payload `xxxxxxxxxx`.

4.  The constellation display showed two BPSK clusters, consistent with
    the BPSK configuration used by the loopback flowgraph.

This is a manual integration-level validation of the simulated loopback
path. It demonstrates that the DATA decoding and MAC parsing path
continued to operate after the parser changes. It is not an over-the-air
test and does not constitute a dedicated test of every Control-frame
subtype.

## 5. Scope and limitations

The work on the MAC layer consisted of source-code analysis, targeted
parser safety changes, compilation, loopback validation, and
documentation of the existing implementation.

The following limitations remain:

-   `mac_impl::phy_in()` assumes a 24-byte header and does not validate
    the input blob length before removing it.
-   Variable-length MAC headers, including full QoS and optional-field
    cases, are not handled comprehensively.
-   Control-frame parsing reports selected subtype and address
    information; it does not fully decode every control-frame format.
-   The loopback validation uses simulated frames and does not validate
    reception through a real radio front end.
-   The observed FER value is specific to the tested loopback run and
    should not be interpreted as a general performance measurement.

These items are potential future improvements and were not required for
the validation reported here.

## 6. Reproduction

From the repository root, build the project with:

``` bash
cmake --build build -j$(nproc)
```

To open the loopback flowgraph with the local hierarchical block paths
configured:

``` bash
export GRC_BLOCKS_PATH="$HOME/.local/state/gnuradio:/usr/share/gnuradio/grc/blocks:/usr/local/share/gnuradio/grc/blocks"
export PYTHONPATH="$HOME/.local/state/gnuradio:$PYTHONPATH"
gnuradio-companion ~/gr-ieee802-11/examples/wifi_loopback.grc
```

Run the flowgraph from GNU Radio Companion and inspect the console
output for the decoded DATA frames and MAC fields.
