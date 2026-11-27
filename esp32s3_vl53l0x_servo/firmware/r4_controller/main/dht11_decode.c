#include "dht11_decode.h"

#include <stdbool.h>
#include <string.h>

static bool between(uint16_t value, uint16_t low, uint16_t high)
{
    return value >= low && value <= high;
}

dht11_decode_status_t dht11_decode(const dht11_pulse_t *pulses, size_t count,
                                 dht11_reading_t *reading)
{
    if (!pulses || !reading) {
        return DHT11_SHORT_FRAME;
    }
    memset(reading, 0, sizeof(*reading));

    size_t first_bit = count;
    for (size_t i = 0; i + 1 < count; ++i) {
        if (pulses[i].level == 0 && pulses[i + 1].level == 1 &&
            between(pulses[i].duration_us, 65, 105) &&
            between(pulses[i + 1].duration_us, 65, 105)) {
            first_bit = i + 2;
            break;
        }
    }
    if (first_bit == count) {
        return DHT11_NO_PREAMBLE;
    }
    if (count - first_bit < 80) {
        return DHT11_SHORT_FRAME;
    }
    for (size_t bit = 0; bit < 40; ++bit) {
        const dht11_pulse_t low = pulses[first_bit + bit * 2];
        const dht11_pulse_t high = pulses[first_bit + bit * 2 + 1];
        if (low.level != 0 || high.level != 1 ||
            !between(low.duration_us, 35, 75)) {
            return DHT11_INVALID_TIMING;
        }
        uint8_t value;
        if (between(high.duration_us, 15, 40)) {
            value = 0;
        } else if (between(high.duration_us, 55, 95)) {
            value = 1;
        } else {
            return DHT11_INVALID_TIMING;
        }
        reading->bytes[bit / 8] =
            (uint8_t)((reading->bytes[bit / 8] << 1) | value);
    }
    const uint8_t checksum = (uint8_t)(reading->bytes[0] + reading->bytes[1] +
                                      reading->bytes[2] + reading->bytes[3]);
    if (checksum != reading->bytes[4]) {
        return DHT11_CHECKSUM_ERROR;
    }
    if (reading->bytes[0] > 100 || reading->bytes[1] > 9 ||
        reading->bytes[2] > 60 || reading->bytes[3] > 9 ||
        (reading->bytes[0] == 100 && reading->bytes[1] != 0)) {
        return DHT11_UNSUPPORTED_RANGE;
    }
    reading->humidity_tenths = reading->bytes[0] * 10U + reading->bytes[1];
    reading->temperature_tenths = reading->bytes[2] * 10U + reading->bytes[3];
    return DHT11_DECODE_OK;
}

const char *dht11_decode_status_name(dht11_decode_status_t status)
{
    switch (status) {
    case DHT11_DECODE_OK: return "OK";
    case DHT11_NO_PREAMBLE: return "NO_PREAMBLE";
    case DHT11_SHORT_FRAME: return "SHORT_FRAME";
    case DHT11_INVALID_TIMING: return "INVALID_TIMING";
    case DHT11_CHECKSUM_ERROR: return "CHECKSUM_ERROR";
    case DHT11_UNSUPPORTED_RANGE: return "UNSUPPORTED_DHT11_RANGE_OR_FORMAT";
    default: return "UNKNOWN";
    }
}
