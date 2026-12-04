#ifndef INCLUDED_IEEE802_11_SIGNAL_VITERBI_DECODER_H
#define INCLUDED_IEEE802_11_SIGNAL_VITERBI_DECODER_H

#include <cstdint>

namespace gr {
namespace ieee802_11 {

struct signal_info {
    uint8_t rate_field;
    uint16_t length_bytes;
    unsigned int encoding;
    unsigned int data_rate_mbps;
    unsigned int n_dbps;
};

bool decode_signal_viterbi(const uint8_t* coded_bits,
                           uint8_t* decoded_bits);

bool parse_signal_info(const uint8_t* decoded_bits,
                       signal_info& info);

bool decode_signal_field(const uint8_t* interleaved_bits, signal_info& info);

} // namespace ieee802_11
} // namespace gr

#endif
