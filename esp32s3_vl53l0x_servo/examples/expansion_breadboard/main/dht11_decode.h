#pragma once

#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint8_t level;
    uint16_t duration_us;
} dht11_pulse_t;

typedef struct {
    uint8_t bytes[5];
    uint16_t humidity_tenths;
    uint16_t temperature_tenths;
} dht11_reading_t;

typedef enum {
    DHT11_DECODE_OK = 0,
    DHT11_NO_PREAMBLE,
    DHT11_SHORT_FRAME,
    DHT11_INVALID_TIMING,
    DHT11_CHECKSUM_ERROR,
    DHT11_UNSUPPORTED_RANGE,
} dht11_decode_status_t;

// Decode the 80 us LOW/HIGH response and 40 bits captured by a 1 MHz RMT RX.
// This is the unsigned DHT11 decimal-byte format, not the DHT22 format.
dht11_decode_status_t dht11_decode(const dht11_pulse_t *pulses, size_t count,
                                 dht11_reading_t *reading);
const char *dht11_decode_status_name(dht11_decode_status_t status);
