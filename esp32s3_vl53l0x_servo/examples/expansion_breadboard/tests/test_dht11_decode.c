#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "dht11_decode.h"

static size_t make_frame(dht11_pulse_t *pulses, const uint8_t bytes[5], int jitter)
{
    size_t count = 0;
    pulses[count++] = (dht11_pulse_t){0, 3}; // tail of host start pulse
    pulses[count++] = (dht11_pulse_t){1, 30};
    pulses[count++] = (dht11_pulse_t){0, 80};
    pulses[count++] = (dht11_pulse_t){1, 80};
    for (size_t bit = 0; bit < 40; ++bit) {
        const int one = (bytes[bit / 8] >> (7 - bit % 8)) & 1;
        const int delta = (bit % 2 == 0) ? jitter : -jitter;
        pulses[count++] = (dht11_pulse_t){0, (uint16_t)(50 + delta)};
        pulses[count++] = (dht11_pulse_t){1, (uint16_t)((one ? 70 : 27) + delta)};
    }
    pulses[count++] = (dht11_pulse_t){0, 50};
    pulses[count++] = (dht11_pulse_t){1, 500};
    return count;
}

int main(void)
{
    dht11_pulse_t pulses[128];
    dht11_reading_t reading;
    const uint8_t normal[5] = {55, 0, 24, 0, 79};
    size_t count = make_frame(pulses, normal, 0);
    assert(dht11_decode(pulses, count, &reading) == DHT11_DECODE_OK);
    assert(reading.humidity_tenths == 550 && reading.temperature_tenths == 240);
    assert(memcmp(reading.bytes, normal, 5) == 0);

    count = make_frame(pulses, normal, 10);
    assert(dht11_decode(pulses, count, &reading) == DHT11_DECODE_OK);
    const uint8_t fractional[5] = {48, 3, 26, 7, 84};
    count = make_frame(pulses, fractional, 0);
    assert(dht11_decode(pulses, count, &reading) == DHT11_DECODE_OK);
    assert(reading.humidity_tenths == 483 && reading.temperature_tenths == 267);

    const uint8_t checksum_error[5] = {55, 0, 24, 0, 78};
    count = make_frame(pulses, checksum_error, 0);
    assert(dht11_decode(pulses, count, &reading) == DHT11_CHECKSUM_ERROR);

    count = make_frame(pulses, normal, 0);
    assert(dht11_decode(pulses, count - 3, &reading) == DHT11_SHORT_FRAME);
    pulses[9].duration_us = 48; // ambiguous HIGH length
    assert(dht11_decode(pulses, count, &reading) == DHT11_INVALID_TIMING);

    count = make_frame(pulses, normal, 0);
    pulses[8].duration_us = 10; // invalid LOW length
    assert(dht11_decode(pulses, count, &reading) == DHT11_INVALID_TIMING);
    count = make_frame(pulses, normal, 0);
    pulses[8].level = 1;
    assert(dht11_decode(pulses, count, &reading) == DHT11_INVALID_TIMING);

    count = make_frame(pulses, normal, 0);
    pulses[2].duration_us = 30;
    assert(dht11_decode(pulses, count, &reading) == DHT11_NO_PREAMBLE);
    const dht11_pulse_t absent[] = {{1, 500}};
    assert(dht11_decode(absent, 1, &reading) == DHT11_NO_PREAMBLE);

    const uint8_t unsupported[5] = {55, 44, 24, 0, 123};
    count = make_frame(pulses, unsupported, 0);
    assert(dht11_decode(pulses, count, &reading) == DHT11_UNSUPPORTED_RANGE);
    assert(dht11_decode(NULL, 0, &reading) == DHT11_SHORT_FRAME);
    puts("PASS: valid DHT11 frames/decimal bytes/timing jitter; rejected bad checksum,"
         " truncated frames, invalid pulse widths/levels, absent preamble and unsupported format.");
    puts("Synthetic pulse tests only; no physical sensor or PCB energization tested.");
    return 0;
}
