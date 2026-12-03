import numpy as np
import pmt
from gnuradio import gr

# Legacy 802.11, FFT shifted: index = subcarrier + 32.
K = np.r_[np.arange(-26, 0), np.arange(1, 27)]
P = np.array([-21, -7, 7, 21])
D = K[~np.isin(K, P)]
LTF = np.array([
    1,1,-1,-1,1,1,-1,1,-1,1,1,1,1,1,1,-1,-1,1,1,-1,1,-1,1,1,1,1,
    1,-1,-1,1,1,-1,1,-1,1,-1,-1,-1,-1,-1,1,1,-1,-1,1,-1,1,-1,1,1,1,1
], dtype=np.float32)


def pilot_sequence():
    # x^7 + x^4 + 1, initial state all ones.
    state = [1] * 7
    seq = []
    for _ in range(127):
        bit = state[3] ^ state[6]
        seq.append(1 - 2 * bit)
        state = [bit] + state[:6]
    return np.array(seq)


class blk(gr.basic_block):
    def __init__(self):
        gr.basic_block.__init__(self, name='OFDM Equalize Symbols',
            in_sig=[(np.complex64, 64)],
            out_sig=[(np.complex64, 48)])
        self.set_tag_propagation_policy(gr.TPP_DONT)
        self.key = pmt.intern('wifi_start')
        self.symbol = -1
        self.polarity = pilot_sequence()
        self.base = np.array([1, 1, 1, -1])
        self.pi = np.searchsorted(K, P)
        self.di = np.searchsorted(K, D)
        self.ltf1 = None
        self.H = None
        self.tag_value = pmt.PMT_NIL

    def forecast(self, noutput_items, ninput_items_required):
        ninput_items_required[0] = 1

    def general_work(self, input_items, output_items):
        inp, out = input_items[0], output_items[0]
        start = self.nitems_read(0)
        tags = {int(t.offset): t.value for t in
                self.get_tags_in_range(0, start, start + len(inp), self.key)}
        consumed = produced = 0
        for i, vector in enumerate(inp):
            if produced >= len(out):
                break
            if start + i in tags:
                self.symbol = 0
                self.tag_value = tags[start + i]
            y = vector[K + 32]
            if self.symbol < 0:
                pass  # Wait for the first LTF tag.
            elif self.symbol == 0:
                self.ltf1 = y.copy()
            elif self.symbol == 1:
                self.H = (self.ltf1 + y) / (2 * LTF)
            else:
                # Equalize the measured complex channel.
                z = np.zeros(52, dtype=np.complex64)
                valid = np.abs(self.H) > max(1e-12, 1e-3 * np.max(np.abs(self.H)))
                np.divide(y, self.H, out=z, where=valid)
                # Remove known pilot signs, then fit phase = a*k + b.
                expected = self.base * self.polarity[(self.symbol - 2) % 127]
                good = valid[self.pi] & (np.abs(z[self.pi]) > 1e-8)
                if np.count_nonzero(good) >= 2:
                    phase = np.unwrap(np.angle(z[self.pi][good] * expected[good]))
                    a, b = np.polyfit(P[good], phase, 1)
                    z *= np.exp(-1j * (a * K + b))
                elif np.any(good):
                    b = np.angle(np.sum(z[self.pi][good] * expected[good]))
                    z *= np.exp(-1j * b)
                if self.symbol == 2:
                    self.add_item_tag(0, self.nitems_written(0) + produced,
                                      self.key, self.tag_value)
                out[produced] = z[self.di]
                produced += 1
            if self.symbol >= 0:
                self.symbol += 1
            consumed += 1
        self.consume(0, consumed)
        return produced
