#pragma once

#include "driver/gpio.h"
#include "hal/adc_types.h"

// Only this independent demo repurposes GPIO1; the production app still has
// servo PWM on GPIO1 and MUST NOT be run with the water sensor attached.
#define WATER_SIGNAL_GPIO GPIO_NUM_1
#define WATER_ADC_UNIT ADC_UNIT_1
#define WATER_ADC_CHANNEL ADC_CHANNEL_0
#define DHT11_DATA_GPIO GPIO_NUM_42

#define EXISTING_K1_GPIO GPIO_NUM_7
#define EXISTING_K2_GPIO GPIO_NUM_2
#define EXISTING_HC_TRIG_GPIO GPIO_NUM_5
#define EXISTING_HC_ECHO_GPIO GPIO_NUM_6

_Static_assert(WATER_SIGNAL_GPIO != DHT11_DATA_GPIO,
               "Water and DHT11 must use separate pins");
_Static_assert(DHT11_DATA_GPIO != EXISTING_K1_GPIO &&
               DHT11_DATA_GPIO != EXISTING_K2_GPIO,
               "Sensor data must not share a relay output");
