#include "signal_viterbi_decoder.h"

#include <algorithm>
#include <array>
#include <limits>

namespace gr {
namespace ieee802_11 {

namespace {

constexpr unsigned int NUM_STATES = 64;
constexpr unsigned int NUM_BITS = 24;
constexpr unsigned int G0 = 0155;
constexpr unsigned int G1 = 0117;
constexpr unsigned int INF = std::numeric_limits<unsigned int>::max() / 4;

unsigned int parity7(unsigned int value)
{
    value ^= value >> 4;
    value ^= value >> 2;
    value ^= value >> 1;
    return value & 1U;
}

} // namespace

bool decode_signal_viterbi(const uint8_t* coded_bits,
                           uint8_t* decoded_bits)
{
    if (!coded_bits || !decoded_bits)
        return false;

    for (unsigned int i = 0; i < 48; ++i) {
        if (coded_bits[i] > 1)
            return false;
    }

    std::array<unsigned int, NUM_STATES> metric;
    std::array<unsigned int, NUM_STATES> next_metric;

    uint8_t predecessor[NUM_BITS][NUM_STATES] = {};
    uint8_t decision[NUM_BITS][NUM_STATES] = {};

    metric.fill(INF);
    metric[0] = 0;

    for (unsigned int t = 0; t < NUM_BITS; ++t) {
        next_metric.fill(INF);

        const unsigned int rx0 = coded_bits[2 * t];
        const unsigned int rx1 = coded_bits[2 * t + 1];

        for (unsigned int state = 0; state < NUM_STATES; ++state) {

            if (metric[state] == INF)
                continue;

            for (unsigned int bit = 0; bit <= 1; ++bit) {

                const unsigned int reg =
                    ((state << 1U) | bit) & 0x7FU;

                const unsigned int next_state = reg & 0x3FU;

                const unsigned int out0 = parity7(reg & G0);
                const unsigned int out1 = parity7(reg & G1);

                const unsigned int branch_metric =
                    (out0 != rx0) + (out1 != rx1);

                const unsigned int candidate =
                    metric[state] + branch_metric;

                if (candidate < next_metric[next_state]) {
                    next_metric[next_state] = candidate;
                    predecessor[t][next_state] =
                        static_cast<uint8_t>(state);
                    decision[t][next_state] =
                        static_cast<uint8_t>(bit);
                }
            }
        }

        metric = next_metric;
    }

    // SIGNAL contains six zero tail bits, so the trellis ends at state 0.
    if (metric[0] == INF)
        return false;

    unsigned int state = 0;

    for (int t = static_cast<int>(NUM_BITS) - 1; t >= 0; --t) {
        decoded_bits[t] = decision[t][state];
        state = predecessor[t][state];
    }

    return state == 0;
}

bool parse_signal_info(const uint8_t* decoded_bits,
                       signal_info& info)
{
    if (!decoded_bits)
        return false;

    for (unsigned int i = 0; i < NUM_BITS; ++i) {
        if (decoded_bits[i] > 1)
            return false;
    }

    // RATE is transmitted MSB first.
    const uint8_t rate =
        (decoded_bits[0] << 3) |
        (decoded_bits[1] << 2) |
        (decoded_bits[2] << 1) |
        decoded_bits[3];

    // LENGTH is transmitted LSB first.
    unsigned int length = 0;
    for (unsigned int i = 0; i < 12; ++i)
        length |= (decoded_bits[5 + i] << i);

    bool parity = false;
    for (unsigned int i = 0; i < 17; ++i)
        parity ^= (decoded_bits[i] != 0);

    if (parity != static_cast<bool>(decoded_bits[17]))
        return false;

    // Reserved bit must be zero.
    if (decoded_bits[4] != 0)
        return false;

    // The six tail bits must be zero.
    for (unsigned int i = 18; i < 24; ++i) {
        if (decoded_bits[i] != 0)
            return false;
    }

    info.rate_field = rate;
    info.length_bytes = static_cast<uint16_t>(length);

    switch (rate) {
    case 0xD:
        info.encoding = 0;
        info.data_rate_mbps = 6;
        info.n_dbps = 24;
        break;
    case 0xF:
        info.encoding = 1;
        info.data_rate_mbps = 9;
        info.n_dbps = 36;
        break;
    case 0x5:
        info.encoding = 2;
        info.data_rate_mbps = 12;
        info.n_dbps = 48;
        break;
    case 0x7:
        info.encoding = 3;
        info.data_rate_mbps = 18;
        info.n_dbps = 72;
        break;
    case 0x9:
        info.encoding = 4;
        info.data_rate_mbps = 24;
        info.n_dbps = 96;
        break;
    case 0xB:
        info.encoding = 5;
        info.data_rate_mbps = 36;
        info.n_dbps = 144;
        break;
    case 0x1:
        info.encoding = 6;
        info.data_rate_mbps = 48;
        info.n_dbps = 192;
        break;
    case 0x3:
        info.encoding = 7;
        info.data_rate_mbps = 54;
        info.n_dbps = 216;
        break;
    default:
        return false;
    }

    return true;
}

bool decode_signal_field(const uint8_t* interleaved_bits, signal_info& info)
{
    std::array<uint8_t, 48> coded_bits{};
    std::array<uint8_t, NUM_BITS> decoded_bits{};
    for (unsigned int i = 0; i < coded_bits.size(); ++i)
        coded_bits[i] = interleaved_bits[3 * (i % 16) + i / 16];

    return decode_signal_viterbi(coded_bits.data(), decoded_bits.data()) &&
           parse_signal_info(decoded_bits.data(), info);
}

} // namespace ieee802_11
} // namespace gr
