# Live Wireshark capture on CachyOS

The receiver streams CRC-valid IEEE 802.11 MPDUs to a local named pipe. Wireshark reads that pipe as its capture interface. This setup uses no UDP or TCP port and needs no monitor-mode network adapter.

## Setup

1. Install the Wireshark GUI and TShark if needed (`sudo pacman -S wireshark-qt wireshark-cli`). Build and install the receiver using the [README](../README.md#build-and-install). Restart GNU Radio Companion after installing its block definitions.
2. Connect the Pluto over USB. Run `iio_info -s` and note the discovered USB URI. Open [`src/CDIG_full.grc`](../src/CDIG_full.grc) in GNU Radio Companion. Set `source_mode` to `pluto`, enter the discovered `pluto_uri`, and set `frequency` to the center of your own 20 MHz test network in the 2.4 GHz band. For example, channel 1 is 2412000000 Hz. Start with `threshold=0.8`, `correlation_window=48` samples and `manual_gain=64` dB. If the device rejects that gain, reduce it to a value supported by the Pluto. [ADALM-Pluto specifications](https://www.analog.com/en/resources/evaluation-hardware-and-software/evaluation-boards-kits/adalm-pluto.html)
3. Create a private capture directory and FIFO and start Wireshark. Keep the **Capture Filter** field empty for this pipe input.

   ```bash
   capture_dir=$(mktemp -d)
   mkfifo -m 600 "$capture_dir/cdig.fifo"
   printf '%s\n' "$capture_dir/cdig.fifo"
   wireshark -k -i "$capture_dir/cdig.fifo" -o wlan.check_fcs:false
   ```

4. Set the Companion `pcap_fifo` parameter to the absolute path printed above. Press **F6** after Wireshark starts. Generate ordinary traffic between your devices on the test network and leave the capture running for several seconds. Stop the graph and save the capture if needed. Start a fresh Wireshark capture before each graph run so that it reads the new pcap header.

The `wlan.check_fcs:false` preference tells Wireshark that the receiver has already stripped the FCS. In the GUI this is **Preferences → Protocols → IEEE 802.11 → Assume packets have FCS**. [Wireshark CLI manual](https://www.wireshark.org/docs/man-pages/wireshark.html) · [IEEE 802.11 dissector preferences](https://gitlab.com/wireshark/wireshark/-/blob/master/epan/dissectors/packet-ieee80211.c)

## Verify packets

| Display filter | Expected result |
|---|---|
| `wlan` | All decoded IEEE 802.11 packets. |
| `wlan.fc.type_subtype == 0x08` | Beacon frames. Expand **Fixed parameters** and **Tagged parameters** to inspect the beacon interval and SSID. |
| `wlan.fc.type == 2` | Data frames. WPA-protected bodies remain encrypted. |
| `wlan.addr == 02:00:00:00:00:02` | Example address filter. For live traffic, substitute an address from your test network. |

Use these in the display-filter bar during or after capture. [IEEE 802.11 display fields](https://www.wireshark.org/docs/dfref/w/wlan.html)

The pipe carries pcap with `LINKTYPE_IEEE802_11` (105). Each record contains a timestamp, captured and original lengths, and the raw MPDU. The first four MAC bytes are Frame Control and Duration/ID. Management and ordinary data frames then carry address fields and Sequence Control. Control frames can be shorter. The GNU Radio decoder checks the over-the-air FCS before forwarding the bytes and strips the four FCS bytes. The pcap contains neither Radiotap headers nor the PHY preamble and SIGNAL symbol.

**Pass.** Wireshark shows packets arriving while GNU Radio runs. At least one frame dissects as IEEE 802.11 and matches the controlled network by transmitter/receiver address or beacon SSID. Save a packet number, subtype, and matching address as evidence.

**Fail.** Wireshark reports pipe or format errors, no matching packet appears, or the captured packet cannot be dissected. Check that the FIFO path matches in both programs and Pluto is tuned to the correct channel. If GNU Radio starts without a reader, it continues decoding with capture disabled for that run. Stop the graph, start Wireshark, then restart the graph. Check the GNU Radio console for decode messages, capture drops, and Pluto overflows. If hardware reception is unclear, repeat with the synthetic check below to isolate the capture transport.

## Capture with TShark

If the Wireshark GUI cannot open the pipe, run TShark as the reader before starting Companion. Use the same `pcap_fifo` path and keep only one capture reader attached.

```bash
tshark -n -l -i "$capture_dir/cdig.fifo" -o wlan.check_fcs:false \
  -w "$capture_dir/cdig.pcapng" -P
```

TShark prints decoded packets while writing the capture. Stop the receiver to end the pipe stream, then open `cdig.pcapng` in Wireshark. If Wireshark reports an interface-permission error, check the installed `dumpcap` permissions. [Wireshark capture privileges](https://wiki.wireshark.org/CaptureSetup/CapturePrivileges)

## Verify the transport without Pluto

Repeat the FIFO setup with `source_mode=synthetic`, `seed=7`, `synthetic_frames=8`, and the default threshold and correlation window. The display filter `wlan` should show eight frames. Stop the graph after the frames arrive. The loss monitor should report eight matched IDs and zero missing.

The automated transport check reads the same FIFO and compares every pcap record byte-for-byte against the corresponding decoder output. It can save the verified pcap for an independent Wireshark or TShark check.

```bash
cdig_results=$(mktemp -d)
python3 -B tests/check_sources.py --csv-dir "$cdig_results"
tshark -r "$cdig_results/synthetic.pcap" -o wlan.check_fcs:false -Y wlan \
  -T fields -e frame.number -e wlan.fc.type_subtype -e wlan.seq
```
