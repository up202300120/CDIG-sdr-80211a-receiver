# CDIG 802.11 OFDM Receiver

A GNU Radio Companion receiver for 20 MHz legacy 802.11 OFDM. [CDIG_full.grc](src/CDIG_full.grc) accepts ADALM-Pluto IQ, recorded IQ, or seeded synthetic frames and decodes them through the MAC layer.

Digital Communications project by Ayrton da Cruz and Jorge Antunes.

## Build and install

Use GNU Radio 3.10 with Companion and `gr-iio`, a C++17 compiler, CMake, pkg-config, Boost headers, spdlog, Python development headers, NumPy, and the pybind11 version used by your GNU Radio package. On the verification host, GNU Radio 3.10.12 used pybind11 3.1.0.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$HOME/.local" \
  -DCDIG_PYTHON_INSTALL_DIR="$(python3 -m site --user-site)/ieee802_11" \
  -DCDIG_GRC_INSTALL_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/gnuradio/cdig"
cmake --build build --parallel
cmake --install build
python3 -c 'from ieee802_11 import decode_signal, decode_mac, parse_mac'
```

Restart Companion after installing block definitions. If a missing-block warning persists, add the installation directory to `GRC_BLOCKS_PATH` before starting Companion.

## Run in Companion

Open [CDIG_full.grc](src/CDIG_full.grc) and press **F6**. Choose the source in the startup dialog and use **Browse** for file replay. The receiver window has editable controls for frequency, threshold, correlation window, and manual Pluto gain. To change the source, stop the flowgraph and press **F6** again.

| Source mode | Setup |
|---|---|
| `pluto` | Set the center frequency in hertz and manual gain in dB. Leave the Pluto URI blank for automatic discovery or use the URI from `iio_info -s`. |
| `file` | Set the recording path. Replay consumes interleaved little-endian `float32` I/Q at the receiver's fixed 20 MS/s configuration. |
| `synthetic` | Set the seed and frame count. The source sends legacy OFDM IQ and provides a frame manifest to the loss monitor. |

| Parameter | Default | Effect |
|---|---:|---|
| Threshold | 0.8 | Normalized short-training correlation threshold, in $(0,1]$. |
| Correlation window | 48 samples | Averaging length for the STF correlation and power estimates, from 1 to 128 samples. The FFT uses the 64 useful samples per legacy OFDM symbol. |
| Manual Pluto gain | 64 dB | RF gain in manual mode, 0 to 73 dB subject to the Pluto limit on the tuned band. |

The project’s **OFDM Equalize Symbols** block feeds both the constellation display and **OFDM Decode SIGNAL**. The SIGNAL block selects the data modulation and passes hard decisions to **WiFi Decode MAC**. The known-frame loss monitor matches decoded identifiers to the synthetic manifest and reports expected, matched, missing, duplicate, and unexpected counts. See the [Wireshark guide](docs/WIRESHARK_TESTING.md) for live capture.

The receiver window has **Constellation**, **Input spectrum**, and **Frame detection** tabs. The frame-detection trace shows the STF correlation when it crosses the configured threshold. Turn on **Print SIGNAL tags in console** to see frame length, encoding, and frequency offset after a valid SIGNAL header.

## Verify

```sh
python3 -B tests/check_receiver.py
python3 -B tests/check_mac_receiver.py
python3 -B tests/check_sources.py --recordings tests/Wifi_Project_Baseband_recordings
```

The teacher recordings are tracked with Git LFS. Run `git lfs pull` after cloning to fetch the IQ files before running the recording tests. Add `--recording Sample3_20MHz_Channel100.bin` to replay a single file. The option can be repeated to select several files. The [course guides](docs/) cover the receiver theory. The native blocks build on [gr-ieee802-11](https://github.com/bastibl/gr-ieee802-11). See [COPYING](COPYING) and the source headers.

## Receiver measurements

At 20 MS/s, the short training field repeats every 16 samples. With a correlation window of $W$ samples, Sync Short compares the normalized metric below against the configured threshold. The power terms $P_W[n]=\sum_{k=0}^{W-1}|x[n-k]|^2$ track both sides of the delay.

$$
M_W[n] = \frac{2\left|\sum_{k=0}^{W-1} x[n-k]\,x^*[n-k-16]\right|}{P_W[n] + P_W[n-16]}.
$$

Sync Long aligns the FFT using the long training field. Each legacy OFDM symbol has 64 useful samples and a 16-sample cyclic prefix. SIGNAL selects the data rate and frame length. DATA decoding checks the FCS before forwarding the MPDU. In synthetic mode the loss monitor computes $N_{\mathrm{missing}}/N_{\mathrm{expected}}$ from the supplied manifest and the distinct decoded IDs.

| Recording channel | IQ samples consumed | CRC-valid frames | Valid frames by rate (Mb/s) |
|---:|---:|---:|---|
| 36 | 200,000,000 | 645 | 6: 332, 12: 17, 24: 296 |
| 6 | 200,000,000 | 174 | 6: 89, 12: 34, 24: 51 |
| 100 | 71,204,864 | 402 | 6: 1, 12: 6, 18: 87, 24: 308 |
| **Total** | **471,204,864** | **1,221** | |

The table and chart show the earlier WiFi Frame Equalizer baseline. All three recordings were consumed to EOF. Repeated baseline replays yielded 642–645 valid frames on channel 36 and 398–402 on channel 100. Replaying all three files through the project’s OFDM Equalize Symbols block yielded 632, 128, and 179 CRC-valid frames on channels 36, 6, and 100, respectively. The recordings have no transmitted-frame manifest for measuring loss.

| Check | Measured result |
|---|---|
| Synchronization and equalization | 165 expected symbols, zero constellation decision errors, 3.236% worst RMS EVM |
| Native SIGNAL and MAC | 11 exact MPDUs across all eight legacy rates, one deliberately bad FCS rejected |
| Known-frame loss | 32/32 default matches, identical output on repeated seed, 4/32 missing with four consecutive IQ slots erased |
| Manual Pluto gain | 0, 32, 64, and 73 dB reached the mock IIO source in manual mode |
| Live pcap FIFO | TShark 5.0.0 received eight synthetic MPDUs with sequence numbers 0–7 in order |

![CRC-valid frame yield from the recordings and matched-frame counts for both sweeps](docs/results/receiver-results.png)

Dashed lines mark the default parameter settings.

On the seeded sweep, the threshold of 0.25 and the one-sample window both reduced decode yield. The default 0.8 threshold and 48-sample window recovered all 32 frames. A threshold of 1.0 rejects all detections because the normalized metric must strictly exceed it. The [measured CSVs](docs/results/) contain the full parameter sweeps.

The 3 December 2026 Pluto capture recorded 18 CRC-valid frames on channel 11 over 30,000,000 received IQ samples, with USB overflows. The new manual-gain path and its over-the-air Wireshark capture still need a connected Pluto. Follow the [live verification procedure](docs/WIRESHARK_TESTING.md).
