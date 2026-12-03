import numpy as np
import pmt
from gnuradio import gr
from collections import deque


class blk(gr.basic_block):

    def __init__(self,
                 threshold=0.8,
                 plateau_length=3,
                 max_frame_samples=43200,
                 buffer_size=256):

        gr.basic_block.__init__(
            self,
            name="OFDM Sync Short",
            in_sig=[
                np.complex64,  # Original IQ
                np.complex64,  # Complex autocorrelation
                np.float32     # Normalized correlation
            ],
            out_sig=[
                np.complex64   # Corrected IQ
            ]
        )

        # Parameters
        self.threshold = threshold
        self.plateau_length = plateau_length
        self.max_frame_samples = max_frame_samples

        # State machine
        self.state = "SEARCH"

        # Detection variables
        self.plateau_count = 0
        self.freq_offset = 0.0

        # Output counter
        self.copy_count = 0

        # Circular buffer
        self.buffer = deque(maxlen=buffer_size)

        # Tag
        self.tag_key = pmt.intern("wifi_start")

        # Pending samples to output
        self.pending = []

    def forecast(self, noutput_items, ninputs):
        return [1] * ninputs

    def general_work(self, input_items, output_items):

        iq = input_items[0]
        autocorr = input_items[1]
        correlation = input_items[2]

        out = output_items[0]

        consumed = 0
        produced = 0

        n = min(
            len(iq),
            len(autocorr),
            len(correlation)
        )

        # First, output any samples already waiting
        while self.pending and produced < len(out):

            sample = self.pending.pop(0)

            phase = -self.freq_offset * self.copy_count

            correction = np.exp(1j * phase)

            out[produced] = sample * correction

            produced += 1
            self.copy_count += 1

            if self.copy_count >= self.max_frame_samples:
                self.state = "SEARCH"
                self.copy_count = 0
                self.plateau_count = 0
                self.pending.clear()
                break

        # Process new input samples
        while consumed < n:

            sample = iq[consumed]
            corr = correlation[consumed]
            ac = autocorr[consumed]

            if self.state == "SEARCH":

                self.buffer.append(sample)

                if corr > self.threshold:
                    self.plateau_count += 1
                else:
                    self.plateau_count = 0

                if self.plateau_count >= self.plateau_length:

                    # Estimate coarse frequency offset
                    self.freq_offset = np.angle(ac) / 16.0

                    self.state = "COPY"
                    self.copy_count = 0

                    # Recover samples saved in the circular buffer
                    self.pending = list(self.buffer)

                    # Mark detected frame
                    self.add_item_tag(
                        0,
                        self.nitems_written(0) + produced,
                        self.tag_key,
                        pmt.from_double(float(self.freq_offset))
                    )

                    self.buffer.clear()

                consumed += 1

            elif self.state == "COPY":

                # Queue current sample
                self.pending.append(sample)
                consumed += 1

                # Output queued samples when space is available
                while self.pending and produced < len(out):

                    s = self.pending.pop(0)

                    phase = -self.freq_offset * self.copy_count
                    correction = np.exp(1j * phase)

                    out[produced] = s * correction

                    produced += 1
                    self.copy_count += 1

                    if self.copy_count >= self.max_frame_samples:

                        self.state = "SEARCH"
                        self.copy_count = 0
                        self.plateau_count = 0
                        self.pending.clear()
                        self.buffer.clear()
                        break

                if self.state == "SEARCH":
                    break

        self.consume_each(consumed)

        return produced