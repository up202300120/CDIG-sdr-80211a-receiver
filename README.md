# CDIG 802.11 OFDM Receiver

A 20 MHz legacy OFDM receiver for GNU Radio Companion and ADALM-Pluto.
[CDIG_full.grc](src/CDIG_full.grc) runs from IQ through MAC parsing.
[CDIG.grc](src/CDIG.grc) is the original receiver and constellation display.

Digital Communications project by Ayrton da Cruz and Jorge Antunes.

## 1. Build and install

Use Linux with GNU Radio 3.10, GNU Radio Companion, and the Pluto IIO blocks
(`gr-iio`). Building the three decoder blocks also requires the GNU Radio
development headers, a C++17 compiler, CMake, pkg-config, Boost headers,
spdlog, Python with NumPy and development headers, and pybind11. Use a
pybind11 version compatible with the one used to build your GNU Radio.

From the repo directory, build and install for your user account:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$HOME/.local" \
  -DCDIG_PYTHON_INSTALL_DIR="$(python3 -m site --user-site)/ieee802_11" \
  -DCDIG_GRC_INSTALL_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/gnuradio/cdig"
cmake --build build --parallel
cmake --install build
python3 -c 'from ieee802_11 import frame_equalizer, decode_mac, parse_mac'
```

## 2. Run in Companion

1. Plug in the Pluto over USB. Open [CDIG_full.grc](src/CDIG_full.grc) in GNU Radio Companion. Restart Companion first if it was open during installation.
2. Set **Receive center frequency** to the channel you want. The live test used **2462000000 Hz** (channel 11). Leave the Pluto URI blank for automatic discovery, or run `iio_info -s` and enter the reported USB URI.
3. Press **F6**. The constellation window shows equalized data tones. The run console shows metadata for CRC-valid frames via Message Debug.

The FFT feeds the original constellation branch and the native receive chain.
**Frame Equalizer** decodes SIGNAL and selects the DATA modulation. **Decode MAC**
recovers the bytes and checks the frame checksum. **Parse MAC** adds header
metadata such as frame subtype and addresses. The
[block guide](doc/OFDM%20SIGNAL%20and%20MAC%20Decode%20Guide.pdf) explains the
signal processing and the interfaces between blocks.

If Companion shows red **Missing Block** boxes, check the import above and
restart Companion so it rescans the installed block definitions. If it warns
about a missing `x-terminal-emulator`, set `xterm_executable` to an installed
terminal such as `/usr/bin/konsole` in the `[grc]` section of your GNU Radio
user configuration.

## 3. Reproduce the tests

```sh
python3 tests/check_receiver.py
python3 tests/check_mac_receiver.py
python3 tests/check_mac_receiver.py --pluto-uri usb:1.3.5 --channels 11 --samples 30000000
```

Replace the example USB URI with yours. Both tests compile the checked-in
Companion graphs. The hardware test receives ambient traffic and prints
aggregate results without saving IQ or frame payloads.

## Results

| Input | Result |
|---|---|
| Generated IQ, original graph | 165 expected symbols, zero constellation decision errors, worst RMS EVM 3.24% |
| Generated IQ, full Companion graph | All eight legacy OFDM rates passed. Eleven frames matched byte-for-byte, parsed metadata matched, and one bad FCS was rejected. |
| Live USB Pluto, full Companion graph | 30,000,000 IQ samples on channel 11, 18 CRC-valid parsed frames |

Actual console summary from 3 December 2026 on GNU Radio 3.10.12 with the
USB-connected ADALM-Pluto tuned to 2462 MHz at 20 MS/s:

```text
Pluto channel 11: 30,000,000 samples, 18 CRC-valid parsed frames
  Subtypes: {'Block ACK': 7, 'RTS': 6, 'CTS': 5}
  Legacy rates (Mb/s): {24: 9, 12: 5, 6: 4}
```

The Pluto reported USB overflows during the capture. The totals describe the
samples received, with possible gaps.

The [course guides](doc/) cover synchronization and equalization. The native
blocks build on [gr-ieee802-11](https://github.com/bastibl/gr-ieee802-11).
See [COPYING](COPYING) and the source headers.
