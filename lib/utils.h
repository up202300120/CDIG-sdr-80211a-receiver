/*
 * Copyright (C) 2013 Bastian Bloessl <bloessl@ccs-labs.org>
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 */
#ifndef INCLUDED_IEEE802_11_UTILS_H
#define INCLUDED_IEEE802_11_UTILS_H

#include <gnuradio/config.h>
#include <ieee802_11/api.h>
#include <cinttypes>
#include <iostream>

namespace gr::ieee802_11 {
enum Encoding {
    BPSK_1_2, BPSK_3_4, QPSK_1_2, QPSK_3_4,
    QAM16_1_2, QAM16_3_4, QAM64_2_3, QAM64_3_4,
};
} // namespace gr::ieee802_11

using gr::ieee802_11::Encoding;

#define MAX_PAYLOAD_SIZE 1500
#define MAX_PSDU_SIZE (MAX_PAYLOAD_SIZE + 28) // MAC, CRC
#define MAX_SYM (((16 + 8 * MAX_PSDU_SIZE + 6) / 24) + 1)
#define MAX_BITS_PER_SYM 288
#define MAX_ENCODED_BITS ((16 + 8 * MAX_PSDU_SIZE + 6) * 2 + MAX_BITS_PER_SYM)

#define dout d_debug&& std::cout
#define mylog(...)                      \
    do {                                \
        if (d_log) {                    \
            d_logger->info(__VA_ARGS__); \
        }                               \
    } while (0);

#pragma pack(push, 1)
struct mac_header {
    // protocol version, type, subtype, to_ds, from_ds, ...
    uint16_t frame_control;
    uint16_t duration;
    uint8_t addr1[6];
    uint8_t addr2[6];
    uint8_t addr3[6];
    uint16_t seq_nr;
};
#pragma pack(pop)

/**
 * WIFI parameters
 */
class ofdm_param
{
public:
    ofdm_param(Encoding e);

    // data rate
    Encoding encoding;
    // rate field of the SIGNAL header
    char rate_field;
    // number of coded bits per sub carrier
    int n_bpsc;
    // number of coded bits per OFDM symbol
    int n_cbps;
    // number of data bits per OFDM symbol
    int n_dbps;

    void print();
};

/**
 * packet specific parameters
 */
class frame_param
{
public:
    frame_param(ofdm_param& ofdm, int psdu_length);
    // PSDU size in bytes
    int psdu_size;
    // number of OFDM symbols (17-11)
    int n_sym;
    // number of padding bits in the DATA field (17-13)
    int n_pad;
    int n_encoded_bits;
    // number of data bits, including service and padding (17-12)
    int n_data_bits;

    void print();
};

#endif /* INCLUDED_IEEE802_11_UTILS_H */
