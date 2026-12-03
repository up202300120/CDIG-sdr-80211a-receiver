#!/usr/bin/env python3
"""Run the tested CDIG Pluto receiver with native SIGNAL and MAC decoding."""
from contextlib import contextmanager
import importlib
from pathlib import Path
import subprocess
import sys
import tempfile

from gnuradio import gr
import pmt


FLOWGRAPH = Path(__file__).with_name("CDIG.grc")
RATES_MBPS = (6, 9, 12, 18, 24, 36, 48, 54)


@contextmanager
def generated_receiver():
    """Compile the existing GRC graph and make its normal entry point available."""
    with tempfile.TemporaryDirectory(prefix="cdig-receiver-") as build:
        subprocess.run(["grcc", "-o", build, str(FLOWGRAPH)], check=True)
        sys.path.insert(0, build)
        try:
            yield importlib.import_module("CDIG")
        finally:
            sys.path.remove(build)


def attach_decoder(receiver):
    """Tap tagged, shifted FFT vectors and return the native MAC parser."""
    import ieee802_11

    equalizer = ieee802_11.frame_equalizer(
        ieee802_11.LS, receiver.get_frequency(), receiver.get_samp_rate(), False, False
    )
    decoder = ieee802_11.decode_mac(False, False)
    parser = ieee802_11.parse_mac(False, False)
    receiver.connect(receiver.fft_vxx_0, equalizer, decoder)
    receiver.msg_connect(decoder, "out", parser, "in")
    return parser


class FrameSummary(gr.basic_block):
    def __init__(self):
        super().__init__(name="MAC frame summary", in_sig=None, out_sig=None)
        self.message_port_register_in(pmt.intern("in"))
        self.set_msg_handler(pmt.intern("in"), self.show_frame)

    def show_frame(self, pdu):
        metadata = pmt.car(pdu)
        encoding = pmt.to_uint64(pmt.dict_ref(
            metadata, pmt.intern("encoding"), pmt.from_uint64(0)
        ))
        subtype = pmt.symbol_to_string(pmt.dict_ref(
            metadata, pmt.intern("subtype"), pmt.intern("unknown subtype")
        ))
        length = pmt.blob_length(pmt.cdr(pdu))
        print(f"{subtype}, {length} bytes, {RATES_MBPS[encoding]} Mb/s", flush=True)


def main():
    with generated_receiver() as generated:
        options = generated.argument_parser().parse_args()

        class Receiver(generated.CDIG):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.frame_summary = FrameSummary()
                self.msg_connect(attach_decoder(self), "out", self.frame_summary, "in")

        generated.main(Receiver, options)


if __name__ == "__main__":
    main()
