// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef INCLUDED_IEEE802_11_DECODE_SIGNAL_H
#define INCLUDED_IEEE802_11_DECODE_SIGNAL_H

#include <gnuradio/block.h>
#include <ieee802_11/api.h>

namespace gr::ieee802_11 {

class IEEE802_11_API decode_signal : virtual public gr::block
{
public:
    using sptr = std::shared_ptr<decode_signal>;

    // Input vectors carry 48 equalized data tones. A wifi_start tag marks SIGNAL.
    static sptr make(double frequency, double bandwidth);
    virtual void set_frequency(double frequency) = 0;
};

} // namespace gr::ieee802_11

#endif
