// SPDX-License-Identifier: GPL-3.0-or-later
#include "utils.h"
#include "viterbi_decoder/signal_viterbi_decoder.h"
#include <gnuradio/io_signature.h>
#include <ieee802_11/constellations.h>
#include <ieee802_11/decode_signal.h>
#include <array>
#include <cmath>

namespace gr::ieee802_11 {
namespace {

constexpr int data_tones = 48;

class decode_signal_impl final : public decode_signal
{
public:
    decode_signal_impl(double frequency, double bandwidth)
        : gr::block("decode_signal",
                    gr::io_signature::make(1, 1, data_tones * sizeof(gr_complex)),
                    gr::io_signature::make(1, 1, data_tones * sizeof(uint8_t))),
          d_frequency(frequency),
          d_bandwidth(bandwidth)
    {
        set_tag_propagation_policy(TPP_DONT);
    }

    void set_frequency(double frequency) override
    {
        gr::thread::scoped_lock lock(d_mutex);
        d_frequency = frequency;
    }

    void forecast(int, gr_vector_int& required) override { required[0] = 1; }

    int general_work(int noutput_items,
                     gr_vector_int& ninput_items,
                     gr_vector_const_void_star& input_items,
                     gr_vector_void_star& output_items) override
    {
        gr::thread::scoped_lock lock(d_mutex);
        auto input = static_cast<const gr_complex*>(input_items[0]);
        auto output = static_cast<uint8_t*>(output_items[0]);
        int consumed = 0;
        int produced = 0;
        std::vector<tag_t> tags;

        for (; consumed < ninput_items[0] && produced < noutput_items; ++consumed) {
            auto symbol = input + consumed * data_tones;
            get_tags_in_window(tags, 0, consumed, consumed + 1, d_start_key);
            if (!tags.empty()) {
                start_frame(symbol, tags.front().value);
                continue;
            }
            if (d_remaining == 0)
                continue;

            if (d_remaining == d_frame_symbols) {
                const auto offset = nitems_written(0) + produced;
                add_item_tag(0, offset, pmt::intern("frame bytes"),
                             pmt::from_uint64(d_info.length_bytes));
                add_item_tag(0, offset, pmt::intern("encoding"),
                             pmt::from_uint64(d_info.encoding));
                add_item_tag(0, offset, pmt::intern("nominal frequency"),
                             pmt::from_double(d_frame_frequency));
                add_item_tag(0, offset, pmt::intern("frequency offset"),
                             pmt::from_double(d_frequency_offset));
            }

            auto decisions = output + produced * data_tones;
            slice(symbol, decisions, *d_modulations[d_info.encoding / 2]);
            --d_remaining;
            ++produced;
        }

        consume_each(consumed);
        return produced;
    }

private:
    void start_frame(const gr_complex* symbol, const pmt::pmt_t& cfo)
    {
        d_remaining = 0;
        std::array<uint8_t, data_tones> decisions;
        slice(symbol, decisions.data(), *d_modulations.front());
        if (!decode_signal_field(decisions.data(), d_info) ||
            d_info.length_bytes < 4 || d_info.length_bytes > MAX_PSDU_SIZE)
            return;

        ofdm_param ofdm(static_cast<Encoding>(d_info.encoding));
        d_frame_symbols = frame_param(ofdm, d_info.length_bytes).n_sym;
        d_remaining = d_frame_symbols;
        d_frame_frequency = d_frequency;
        const double radians_per_cycle = 2 * std::acos(-1.0);
        const double radians_per_sample = pmt::is_real(cfo) ? pmt::to_double(cfo) : 0.0;
        d_frequency_offset = radians_per_sample * d_bandwidth / radians_per_cycle;
    }

    static void slice(const gr_complex* symbol,
                      uint8_t* decisions,
                      gr::digital::constellation& modulation)
    {
        for (int i = 0; i < data_tones; ++i)
            decisions[i] = static_cast<uint8_t>(modulation.decision_maker(symbol + i));
    }

    gr::thread::mutex d_mutex;
    double d_frequency;
    const double d_bandwidth;
    double d_frame_frequency = 0.0;
    double d_frequency_offset = 0.0;
    int d_frame_symbols = 0;
    int d_remaining = 0;
    signal_info d_info{};
    const pmt::pmt_t d_start_key = pmt::intern("wifi_start");
    const std::array<gr::digital::constellation_sptr, 4> d_modulations{
        constellation_bpsk::make(), constellation_qpsk::make(),
        constellation_16qam::make(), constellation_64qam::make()
    };
};

} // namespace

decode_signal::sptr decode_signal::make(double frequency, double bandwidth)
{
    return gnuradio::make_block_sptr<decode_signal_impl>(frequency, bandwidth);
}

} // namespace gr::ieee802_11
