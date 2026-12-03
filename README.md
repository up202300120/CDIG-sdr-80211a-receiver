# IEEE 802.11 OFDM Receiver in GNU Radio

Digital Communications (CDIG) project by Ayrton da Cruz and Jorge Antunes.

The ADALM-Pluto flowgraph receives 20 MHz IEEE 802.11 legacy OFDM through symbol
equalization. Each output vector contains 48 complex data subcarriers, in
ascending frequency order. A `wifi_start` tag marks the first output vector
(the SIGNAL symbol) and carries the carrier frequency offset in radians/sample.

## Run the receiver

Open [src/CDIG.grc](src/CDIG.grc) in GNU Radio Companion 3.10.12 with `gr-iio`.
Connect the Pluto over USB and run the flowgraph with F6. The constellation plot
shows the equalized data subcarriers. The default receive frequency is
2412 MHz (channel 1). Set the frequency to 2462 MHz for channel 11, where the
live validation found legacy OFDM traffic. Leave the Pluto URI blank for
automatic discovery, or use the USB URI shown by `iio_info -s`.

To run the generated program directly:

```sh
grcc -o /tmp/cdig-build src/CDIG.grc
python3 /tmp/cdig-build/CDIG.py --frequency 2462000000
```

Use a Python environment that can import the installed GNU Radio bindings,
NumPy, PMT and PyQt5.

## Receive chain

1. **Sync Short** detects the 16-sample short-training repetition using a
   48-sample normalized autocorrelation. Its phase estimates the coarse carrier
   offset. A fresh detection can supersede an earlier burst.
2. **Sync Long** finds the two long-training symbols with a matched filter and
   uses their phase difference to remove the residual carrier offset. It
   forwards the two training symbols and extracts complete 64-sample windows
   from the subsequent 80-sample OFDM symbols.
3. **FFT and equalization** use a shifted 64-point FFT. The equalizer averages
   the two training symbols to estimate the complex channel at each occupied
   bin. It uses the four pilots to correct common phase and a phase slope
   across the subcarriers before returning the 48 data bins.

The production flowgraph ends at the equalizer. Its output can include extra
vectors after a packet ends because the receive chain does not use a decoded
SIGNAL length. The test script checks SIGNAL headers separately. The Pluto
reported overflows during live captures, so those captures may contain gaps.

## Reproduce the tests

```sh
python3 tests/check_receiver.py
python3 tests/check_receiver.py --pluto-uri usb:1.3.5 --channels 11 --samples 30000000
```

The test compiles the GRC file and probes its 48-bin output. The generated IQ
cases check equalized bin values, decisions, carrier offset, SIGNAL headers,
pilot polarity wraparound, reacquisition and noise rejection. The Pluto test
receives ambient traffic and checks the first equalized symbol against the
legacy SIGNAL rate, reserved bit, parity, tail and BPSK constellation. Use
your Pluto's current URI if it differs from the example.

## References

The receiver architecture follows Bloessl, Segata, Sommer and Dressler,
“An IEEE 802.11a/g/p OFDM Receiver for GNU Radio,” SRIF 2013. The
[companion GNU Radio implementation](https://github.com/bastibl/gr-ieee802-11/tree/maint-3.10)
provides the reference training and pilot values. The [doc](doc) directory
contains the course notes and block guides.
