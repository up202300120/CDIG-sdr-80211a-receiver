
import numpy as np
import pmt
from gnuradio import gr


class blk(gr.basic_block):

    def __init__(self):

        gr.basic_block.__init__(
            self,
            name="OFDM Sync Long",
            in_sig=[np.complex64, np.complex64],
            out_sig=[np.complex64]
        )

        # Synchronization parameters
        self.sync_length = 320

        # State machine
        self.state = "WAIT"

        # Sample counters
        self.offset = 0
        self.output_count = 0

        # Frequency estimates
        self.short_cfo = 0.0
        self.fine_cfo = 0.0

        # LTF detection
        self.frame_start = 0
        self.correlations = []

        # Output tag
        self.tag_key = pmt.intern("wifi_start")
        self.tag_written = False
        self.last_start_tag = -1

        # Known 64-sample LTF matched-filter coefficients
        # Standard shifted frequency-domain LTF (bins -32 through +31).
        ltf_freq = np.array([0]*6 + [1,1,-1,-1,1,1,-1,1,-1,1,1,1,1,1,1,-1,-1,1,1,-1,1,-1,1,1,1,1] + [0] + [1,-1,-1,1,1,-1,1,-1,1,-1,-1,-1,-1,-1,1,1,-1,-1,1,-1,1,-1,1,1,1,1] + [0]*5, dtype=np.complex64)
        self.LONG = np.fft.ifft(np.fft.ifftshift(ltf_freq)).astype(np.complex64)
        self.LONG_REVERSED = np.conj(self.LONG)

        # Disable automatic tag propagation.
        self.set_tag_propagation_policy(gr.TPP_DONT)


    def forecast(self, noutput_items, ninputs):
        if self.state == "SYNC":
            return [64] * ninputs

        return [1] * ninputs


    def find_frame_start(self):

        strongest = sorted(
            self.correlations,
            key=lambda item: abs(item[0]),
            reverse=True
        )[:4]

        # Debug information
        print("\n--- Sync Long Search ---")

        for value, position in strongest:
            print(
                f"Position: {position}, "
                f"Magnitude: {abs(value):.5f}, "
                f"Phase: {np.angle(value):.5f}"
            )

        magnitudes = [
            abs(value) for value, pos in self.correlations
        ]

        print("Mean correlation:", np.mean(magnitudes))
        print("Maximum correlation:", np.max(magnitudes))

        self.correlations.clear()

        self.frame_start = self.sync_length
        self.fine_cfo = 0.0

        # Prefer exactly 64 samples apart
        for target in (64, 63, 65):

            for i in range(len(strongest)):

                for k in range(i + 1, len(strongest)):

                    first, first_pos = strongest[i]
                    second, second_pos = strongest[k]

                    if first_pos > second_pos:
                        first, second = second, first
                        first_pos, second_pos = second_pos, first_pos

                    difference = second_pos - first_pos

                    if difference == target:

                        self.frame_start = first_pos

                        self.fine_cfo = (
                            np.angle(first * np.conj(second))
                            / difference
                        )

                        print("LTF pair FOUND")
                        print("LTF 1:", first_pos)
                        print("LTF 2:", second_pos)
                        print("Separation:", difference)
                        print("Fine CFO:", self.fine_cfo)

                        return True

        print("No valid LTF pair found")

        return False


    def general_work(self, input_items, output_items):

        iq = input_items[0]
        iq_delayed = input_items[1]

        out = output_items[0]

        ninput = min(len(iq), len(iq_delayed), 8192)
        noutput = len(out)

        consumed = 0
        produced = 0

        # -------------------------------------------------
        # Read the wifi_start tag from Sync Short.
        # Its value contains the coarse CFO estimate.
        # -------------------------------------------------

        nread = self.nitems_read(0)

        if ninput > 0:

            tags = self.get_tags_in_range(
                0,
                nread,
                nread + ninput,
                self.tag_key
            )

            tags.sort(key=lambda tag: tag.offset)

            tags = [t for t in tags if t.offset != self.last_start_tag]
            if tags:

                tag = tags[0]

                if tag.offset > nread:

                    ninput = min(ninput, tag.offset - nread)

                else:

                    self.last_start_tag = tag.offset
                    self.short_cfo = pmt.to_double(tag.value)

                    if self.state == "COPY":
                        self.state = "RESET"

                    elif self.state == "SYNC" and self.offset > 0:
                        self.offset = 0
                        self.correlations.clear()

                    elif self.state == "WAIT":
                        self.state = "SYNC"


        # -------------------------------------------------
        # WAIT: ignore samples until the next packet tag.
        # -------------------------------------------------

        if self.state == "WAIT":

            consumed = ninput

        # -------------------------------------------------
        # SYNC: correlate against the known LONG sequence.
        # -------------------------------------------------

        elif self.state == "SYNC":

            remaining = self.sync_length - self.offset

            # A 64-sample correlation window needs
            # 63 samples of look-ahead.
            n_correlations = min(
                remaining,
                max(ninput - 63, 0)
            )

            for j in range(n_correlations):

                window = iq[j:j + 64]

                correlation = np.dot(
                    window,
                    self.LONG_REVERSED
                )

                self.correlations.append(
                    (complex(correlation), self.offset)
                )

                self.offset += 1

            consumed = n_correlations

            # We have searched 320 possible positions.
            if self.offset == self.sync_length:

                if self.find_frame_start():

                    print(
                        "[Sync Long] LTF detected at sample:",
                        self.frame_start
                    )

                    print(
                        "[Sync Long] Fine CFO:",
                        self.fine_cfo,
                        "rad/sample"
                    )

                    # The delayed input is now aligned
                    # with the beginning of the search window.
                    self.offset = 0
                    self.output_count = 0
                    self.tag_written = False
                    self.state = "COPY"

                else:

                    print("[Sync Long] LTF not found.")

                    self.offset = 0
                    self.correlations.clear()
                    self.state = "WAIT"


        # -------------------------------------------------
        # COPY: fine frequency correction and CP removal.
        # -------------------------------------------------

        elif self.state == "COPY":

            while consumed < ninput and produced < noutput:

                relative_position = self.offset - self.frame_start

                # Mark the beginning of the synchronized output.
                if relative_position == 0 and not self.tag_written:

                    self.add_item_tag(
                        0,
                        self.nitems_written(0) + produced,
                        self.tag_key,
                        pmt.from_double(
                            float(self.short_cfo - self.fine_cfo)
                        )
                    )

                    self.tag_written = True

                # Keep the two 64-sample LTF symbols.
                # Afterwards, remove the 16-sample CP
                # from every 80-sample OFDM symbol.
                keep_sample = (
                    relative_position >= 0 and
                    (
                        relative_position < 128 or
                        ((relative_position - 128) % 80) > 15
                    )
                )

                if keep_sample:

                    phase = self.offset * self.fine_cfo

                    correction = np.exp(1j * phase)

                    out[produced] = (
                        iq_delayed[consumed] * correction
                    )

                    produced += 1

                consumed += 1
                self.offset += 1


        # -------------------------------------------------
        # RESET: align the next output to a 64-sample
        # boundary before searching for another packet.
        # -------------------------------------------------

        elif self.state == "RESET":

            while produced < noutput:

                if (self.output_count + produced) % 64 == 0:

                    self.offset = 0
                    self.correlations.clear()
                    self.state = "SYNC"
                    break

                out[produced] = 0j
                produced += 1


        # Update scheduler counters.
        self.output_count += produced

        self.consume_each(consumed)

        return produced
