/* Executes the production bank source with a fault-injecting I2C/sensor backend.
 * Does not emulate the ST sensor silicon/PAL calibration or prove physical operation. */
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#define R4_TOF_BANK_HOST_TEST 1
#include "../main/r4_tof_bank.c"

#if R4_TWO_TOF_RELAY_TEST
enum { expected_sensors = 2, last_bus0_sensor = 0 };
#elif R4_THREE_TOF_MOTOR_TEST
enum { expected_sensors = 3, last_bus0_sensor = 2 };
#else
enum { expected_sensors = 4, last_bus0_sensor = 2 };
#endif

#define STANDALONE_BANK_TEST (R4_J3_ONLY_RELAY_TEST || R4_J4_ONLY_RELAY_TEST || R4_J12_ONLY_RELAY_TEST || R4_J13_ONLY_RELAY_TEST)
#if R4_J3_ONLY_RELAY_TEST
enum { single_slot = 0, single_bus = 0, connector = 3 };
#elif R4_J4_ONLY_RELAY_TEST
enum { single_slot = 1, single_bus = 1, connector = 4 };
#elif R4_J12_ONLY_RELAY_TEST
enum { single_slot = 2, single_bus = 0, connector = 12 };
#elif R4_J13_ONLY_RELAY_TEST
enum { single_slot = 3, single_bus = 1, connector = 13 };
#endif

typedef struct {
    bool present, awake, started;
    uint8_t address, model, revision;
    unsigned releases, reinit, cold_inits, spad_reads, shots_started;
    int64_t ready_at;
    uint8_t range_status;
    uint16_t distance_mm;
} hw_t;
static hw_t hw[4];
static struct mock_bus mock_bus[2] = {{0},{1}};
static unsigned live_handles,collision_count,callback_count;
static int64_t clock_us;
static int fail_address=-1, fail_identity_after_address=-1, fail_create=-1, wrong_io=-1;
static int fail_ready=-1, never_ready=-1, masked_error=-1, bus_create_fail=-1;
static int masked_ready=-1;
static unsigned ready_delay_us, data_delay_us;
static unsigned live_buses;
static int rogue_at29_bus = -1;
static uint32_t errors;
static unsigned pair_of(unsigned i) { return i==0||i==2 ? 0:1; }
void test_log(const char *tag,const char *fmt,...) { (void)tag;(void)fmt; }
const char *esp_err_to_name(esp_err_t e) { (void)e;return "mock"; }
int64_t esp_timer_get_time(void) { return clock_us; }
void vTaskDelay(unsigned ms) { clock_us+=(int64_t)ms*1000; }
static int find(unsigned pair,uint8_t addr) {
 int found=-1;unsigned count=0;
 for(unsigned i=0;i<4;i++) if(pair_of(i)==pair&&hw[i].present&&hw[i].awake&&hw[i].address==addr){found=(int)i;count++;}
 if(count>1)collision_count++;
 return count==1?found:-1;
}
esp_err_t gpio_set_level(int pin,int level) {
 int i=pin==10?0:pin==5?2:pin==6?3:-1;assert(i>=0); // no relay or unrelated GPIO writes
#if STANDALONE_BANK_TEST
 if (i != single_slot) assert(level == 0);
#else
 if(i>=expected_sensors) assert(level==0);
#endif
 if(i==wrong_io)return ESP_FAIL;
 if(!level){assert(!samples[i].valid);hw[i].awake=false;hw[i].address=0x29;hw[i].started=false;}
 else {hw[i].awake=true;hw[i].releases++;find(pair_of(i),hw[i].address);}
 return ESP_OK;
}
esp_err_t gpio_config(const gpio_config_t *c){assert(c->mode==GPIO_MODE_OUTPUT_OD&&c->pull_up_en==0&&c->pull_down_en==0);assert(c->pin_bit_mask==((1ULL<<10)|(1ULL<<5)|(1ULL<<6)));return ESP_OK;}
esp_err_t i2c_new_master_bus(const i2c_master_bus_config_t *c,i2c_master_bus_handle_t *out){
#if STANDALONE_BANK_TEST
 assert(c->i2c_port == single_bus);
#endif
#if R4_TWO_TOF_RELAY_TEST
 assert(c->glitch_ignore_cnt==15);
#else
 assert(c->glitch_ignore_cnt==7);
#endif
 assert(!c->flags.enable_internal_pullup);assert(c->sda_io_num==(c->i2c_port?11:8));assert(c->scl_io_num==(c->i2c_port?12:9));
 if(c->i2c_port==bus_create_fail)return ESP_ERR_NO_MEM;
 *out=&mock_bus[c->i2c_port];live_buses++;return ESP_OK;}
esp_err_t i2c_del_master_bus(i2c_master_bus_handle_t b){(void)b;assert(live_buses);live_buses--;return ESP_OK;}
esp_err_t i2c_master_bus_reset(i2c_master_bus_handle_t b){(void)b;return ESP_OK;}
esp_err_t i2c_master_probe(i2c_master_bus_handle_t b,uint8_t a,int timeout){
 assert(timeout==30);
#if R4_J13_ONLY_RELAY_TEST
 assert(b->pair == single_bus && (a == 0x29 || a == 0x30 || a == 0x31));
#elif STANDALONE_BANK_TEST
 assert(b->pair == single_bus && (a == 0x29 || a == 0x30));
#elif R4_TWO_TOF_RELAY_TEST
 assert(a!=0x31); // No secondary address exists on either active bus.
#elif R4_THREE_TOF_MOTOR_TEST
 assert(b->pair!=1 || a!=0x31); // J13's assigned address is excluded from probes.
#endif
 return find(b->pair,a)>=0||(rogue_at29_bus==(int)b->pair&&a==0x29)?ESP_OK:ESP_ERR_NOT_FOUND;
}
esp_err_t vl53l0x_create_at_address(vl53l0x_handle_t *out,i2c_master_bus_handle_t b,uint8_t a){
 assert(!*out);int i=find(b->pair,a);if(i<0)return ESP_ERR_NOT_FOUND;if(i==fail_create)return ESP_ERR_NO_MEM;
 *out=malloc(sizeof(**out));assert(*out);**out=(struct mock_sensor_handle){(unsigned)i,a};live_handles++;return ESP_OK;}
esp_err_t vl53l0x_destroy(vl53l0x_handle_t h){if(h){assert(live_handles);live_handles--;free(h);}return ESP_OK;}
esp_err_t vl53l0x_set_address(vl53l0x_handle_t h,i2c_master_bus_handle_t b,uint8_t a){
 assert(b->pair==pair_of(h->index));hw[h->index].address=a;h->address=a;
 return (int)h->index==fail_address?ESP_FAIL:ESP_OK;}
esp_err_t vl53l0x_read_identity(vl53l0x_handle_t h,uint8_t *m,uint8_t *r){
 int i=find(pair_of(h->index),h->address);if(i<0)return ESP_ERR_NOT_FOUND;
 if(i==fail_identity_after_address&&h->address!=0x29)return ESP_FAIL;
 *m=hw[i].model;*r=hw[i].revision;return ESP_OK;}
esp_err_t vl53l0x_reinitialize(vl53l0x_handle_t h,uint32_t timeout){assert(timeout==100);hw[h->index].reinit++;hw[h->index].started=false;return ESP_OK;}
esp_err_t vl53l0x_init(vl53l0x_handle_t h){hw[h->index].cold_inits++;hw[h->index].started=false;return ESP_OK;}
esp_err_t vl53l0x_get_reference_spads(vl53l0x_handle_t h,vl53l0x_ref_spad_calibration_t *s){
 hw[h->index].spad_reads++;
 *s=(vl53l0x_ref_spad_calibration_t){.count=6,.is_aperture=true};
 return ESP_OK;
}
esp_err_t vl53l0x_perform_ref_spad_management(vl53l0x_handle_t h,vl53l0x_ref_spad_calibration_t *s){(void)h;(void)s;return ESP_OK;}
esp_err_t vl53l0x_perform_ref_calibration(vl53l0x_handle_t h,vl53l0x_ref_calibration_t *r){(void)r;if((int)h->index==masked_error)errors++;return ESP_OK;}
esp_err_t vl53l0x_set_profile(vl53l0x_handle_t h,int p){(void)h;assert(p==VL53L0X_PROFILE_DEFAULT);return ESP_OK;}
esp_err_t vl53l0x_set_timing_budget(vl53l0x_handle_t h,uint32_t us){(void)h;assert(us==33000);return ESP_OK;}
esp_err_t vl53l0x_set_mode(vl53l0x_handle_t h,int m){(void)h;assert(m==VL53L0X_MODE_SINGLE);return ESP_OK;}
esp_err_t vl53l0x_clear_interrupt_mask(vl53l0x_handle_t h){(void)h;return ESP_OK;}
esp_err_t vl53l0x_start_measurement(vl53l0x_handle_t h){hw[h->index].shots_started++;hw[h->index].started=true;hw[h->index].ready_at=clock_us+33000;return ESP_OK;}
esp_err_t vl53l0x_get_ready(vl53l0x_handle_t h,bool *r)
{
    clock_us += ready_delay_us;
    if ((int)h->index == fail_ready) return ESP_FAIL;
    if ((int)h->index == masked_ready) ++errors;
    *r = (int)h->index != never_ready && hw[h->index].started && clock_us >= hw[h->index].ready_at;
    return ESP_OK;
}
esp_err_t vl53l0x_get_data(vl53l0x_handle_t h,vl53l0x_data_t *d)
{
    hw_t *sensor = &hw[h->index];
    assert(sensor->started);
    clock_us += data_delay_us;
    sensor->started = false;
    *d = (vl53l0x_data_t){.distance_mm = sensor->distance_mm, .range_status = sensor->range_status,
                          .valid = sensor->range_status == 0};
    return ESP_OK;
}
uint32_t vl53l0x_comm_error_count(void){return errors;}
static void observe(unsigned i,const r4_tof_sample_t *s,void *ctx){
 (void)ctx;
#if STANDALONE_BANK_TEST
 assert(i == single_slot);
#else
 assert(i<expected_sensors);
#endif
 if (s->completed_us > 0) {
     assert(s->range_status == hw[i].range_status && s->distance_mm == hw[i].distance_mm);
     assert(s->valid == (s->range_status == 0 && s->distance_mm > 0));
 } else {
     assert(s->range_status == UINT8_MAX && !s->valid && s->distance_mm == 0);
 }
 callback_count++;
}
static void fresh(void){
 for(unsigned i=0;i<4;i++){if(sensors[i])vl53l0x_destroy(sensors[i]);sensors[i]=NULL;hw[i]=(hw_t){.present=true,.awake=true,.address=0x29,.model=0xee,.revision=0x10,.distance_mm=60+i};}
 assert(live_handles==0);memset(samples,0,sizeof(samples));memset(pair_ready,0,sizeof(pair_ready));memset(retry_at,0,sizeof(retry_at));memset(buses,0,sizeof(buses));
 initialized=false;active_index=-1;next_index=FIRST_TOF_INDEX;clock_us=1000;live_buses=0;errors=0;collision_count=0;callback_count=0;
 fail_address=fail_identity_after_address=fail_create=wrong_io=fail_ready=never_ready=masked_error=masked_ready=bus_create_fail=-1;rogue_at29_bus=-1;
 ready_delay_us = data_delay_us = 0;
 r4_tof_bank_set_observer(observe,NULL);
}
static void polls(unsigned count){r4_tof_sample_t out[4];for(unsigned i=0;i<count;i++){r4_tof_bank_poll(out);clock_us+=20000;assert(collision_count==0);}}
#if R4_J13_ONLY_RELAY_TEST
static void assert_only_j13_ranging(void)
{
    assert(pair_ready[1] && !pair_ready[0] && live_buses == 1 && !buses[0]);
    assert(sensors[3] && hw[3].address == 0x31 && hw[3].shots_started >= 3);
    assert(hw[3].releases && hw[3].cold_inits && hw[3].spad_reads);
    assert(samples[3].valid && samples[3].distance_mm == hw[3].distance_mm);
    assert(!hw[1].cold_inits && !hw[1].reinit && !hw[1].spad_reads);
    if (hw[1].present) assert(hw[1].address == 0x30);
    for (unsigned i = 0; i < 3; ++i) {
        assert(!hw[i].releases && !hw[i].shots_started);
        if (i != 1) assert(!hw[i].awake);
        assert(!samples[i].valid && samples[i].range_status == UINT8_MAX);
    }
}

static void start_j13_test(void)
{
    assert(r4_tof_bank_init() == ESP_OK);
    polls(25);
}

int main(void)
{
    unsigned tests = 0;
    const uint8_t j4_start_addresses[] = {0, 0x29, 0x30};
    for (unsigned i = 0; i < sizeof(j4_start_addresses); ++i) {
        fresh();
        hw[1].present = j4_start_addresses[i] != 0;
        hw[1].address = j4_start_addresses[i];
        hw[3].address = 0x31; // XSHUT returns J13 to the default address on MCU restart.
        start_j13_test();
        assert_only_j13_ranging();
        ++tests;
    }

    fresh();
    hw[3].present = false;
    start_j13_test();
    assert(!pair_ready[1] && !samples[3].valid && !hw[1].shots_started);
    hw[3].present = true;
    clock_us += RETRY_US;
    polls(25);
    assert_only_j13_ranging();
    ++tests;

    fail_ready = 3;
    polls(6);
    assert(!pair_ready[1] && !samples[3].valid && !hw[3].awake);
    assert(!hw[1].shots_started && !samples[1].valid);
    fail_ready = -1;
    clock_us += RETRY_US;
    polls(25);
    assert_only_j13_ranging();
    ++tests;

    fresh();
    hw[1].address = 0x30;
    rogue_at29_bus = 1;
    start_j13_test();
    assert(!pair_ready[1] && !samples[3].valid && !hw[3].releases);
    ++tests;

    fresh();
    hw[1].address = 0x31;
    start_j13_test();
    assert(!pair_ready[1] && !samples[3].valid && !hw[3].releases);
    ++tests;

    fresh();
    fail_address = 1;
    start_j13_test();
    assert(!pair_ready[1] && !samples[3].valid && !hw[3].releases);
    fail_address = -1;
    clock_us += RETRY_US;
    polls(25);
    assert_only_j13_ranging();
    ++tests;

    fresh();
    hw[1].model = 0;
    start_j13_test();
    assert(!pair_ready[1] && !hw[3].releases);
    ++tests;
    fresh();
    printf("PASS %u standalone J13 bank scenarios\n", tests);
    return 0;
}
#elif STANDALONE_BANK_TEST
int main(void)
{
    unsigned tests = 0;
    const uint8_t boot_addresses[] = {0x29, 0x30};
    for (unsigned i = 0; i < sizeof(boot_addresses); ++i) {
        fresh();
        hw[single_slot].address = boot_addresses[i];
        assert(r4_tof_bank_init() == ESP_OK && live_buses == 1 && !buses[1 - single_bus]);
        polls(30);
        assert(!pair_ready[1 - single_bus] && pair_ready[single_bus] && live_handles == 1);
        assert(hw[single_slot].address == 0x30 && hw[single_slot].shots_started >= 3);
#if R4_J3_ONLY_RELAY_TEST || R4_J12_ONLY_RELAY_TEST
        assert(hw[single_slot].releases == 1 && hw[single_slot].cold_inits == 1 &&
               hw[single_slot].spad_reads == 1 && hw[single_slot].reinit == 0);
#else
        assert(hw[single_slot].releases == 0 && hw[single_slot].reinit == 1);
#endif
        assert(samples[single_slot].valid && samples[single_slot].distance_mm == 60U + single_slot);
        for (unsigned i = 0; i < R4_TOF_COUNT; ++i) {
            if (i == single_slot) continue;
            assert(!hw[i].releases && !hw[i].shots_started && !sensors[i]);
            if (i != 1) assert(!hw[i].awake); // J4 has no XSHUT pin.
            assert(!samples[i].valid && samples[i].range_status == UINT8_MAX);
        }
        ++tests;
    }
    fresh();
    hw[single_slot].present = false;
    assert(r4_tof_bank_init() == ESP_OK);
    polls(20);
    assert(!pair_ready[single_bus] && live_handles == 0 && !samples[single_slot].valid);
    hw[single_slot].present = true;
    clock_us += RETRY_US;
    polls(20);
    assert(pair_ready[single_bus] && live_handles == 1 && samples[single_slot].valid);
    ++tests;
    const int64_t last_valid_us = samples[single_slot].completed_us;
    fail_ready = single_slot;
    polls(2);
    assert(pair_ready[single_bus] && samples[single_slot].valid && samples[single_slot].completed_us == last_valid_us);
    polls(1);
    assert(!pair_ready[single_bus] && !samples[single_slot].valid && live_handles == 0);
    ++tests;
    fresh();
    hw[single_slot].address = 0x30;
    rogue_at29_bus = single_bus;
    assert(r4_tof_bank_init() == ESP_OK);
    polls(12);
    assert(!pair_ready[single_bus] && !samples[single_slot].valid && live_handles == 0);
    ++tests;
    fresh();
    printf("PASS %u standalone J%d bank scenarios\n", tests, connector);
    return 0;
}
#else
static void init_both(void){assert(r4_tof_bank_init()==ESP_OK);polls(2);}
static void begin_known_good_shot(unsigned index)
{
    fresh();
    init_both();
    for (unsigned n = 0; n < 30; ++n) {
        polls(1);
        if (active_index == (int)index && samples[0].valid && samples[1].valid && samples[last_bus0_sensor].valid)
            return;
    }
    assert(!"expected a new shot after the active sensors had published");
}

static void test_ready_error_policy(void)
{
    r4_tof_sample_t out[R4_TOF_COUNT];
#if R4_TEST_WITH_BLOWER
    for (unsigned failures = 1; failures <= 3; ++failures) {
        unsigned target = failures == 2 ? 0 : last_bus0_sensor;
        begin_known_good_shot(target);
        const vl53l0x_handle_t j3 = sensors[0], j12 = sensors[2];
        const int64_t previous[] = {samples[0].completed_us, samples[2].completed_us};
        const int64_t shot_start = started_us;
        const unsigned shots = hw[target].shots_started;
        const unsigned notifications = callback_count;
        for (unsigned attempt = 1; attempt <= failures; ++attempt) {
            // Exercise both an explicit I/O failure and a PAL success with a new I2C error.
            fail_ready = attempt == 2 ? -1 : (int)target;
            masked_ready = attempt == 2 ? (int)target : -1;
            r4_tof_bank_poll(out);
            if (attempt <= 2) {
                assert(active_index == (int)target && started_us == shot_start);
                assert(hw[target].shots_started == shots && hw[target].started);
                assert(sensors[0] == j3 && sensors[2] == j12 && live_handles == expected_sensors);
                assert(out[0].valid && out[0].completed_us == previous[0]);
                assert(out[2].valid == (expected_sensors > 2) && out[2].completed_us == previous[1]);
                assert(callback_count == notifications);
            }
            clock_us += 20000;
        }
        fail_ready = masked_ready = -1;
        if (failures < 3) {
            r4_tof_bank_poll(out);
            assert(pair_ready[0] && sensors[0] == j3 && sensors[2] == j12);
            assert(out[target].valid && out[target].completed_us == clock_us);
            assert(hw[target].shots_started == shots && callback_count == notifications + 1);
        } else {
            assert(!pair_ready[0] && !out[0].valid && !out[2].valid);
            assert(sensors[0] == NULL && sensors[2] == NULL && live_handles == 1);
        }
        assert(pair_ready[1] && out[1].valid);
    }
    begin_known_good_shot(last_bus0_sensor);
    fail_ready = last_bus0_sensor;
    const int64_t deadline = started_us + 180000;
    clock_us = deadline - 1;
    r4_tof_bank_poll(out);
    assert(pair_ready[0] && active_index == last_bus0_sensor);
    clock_us = deadline;
    r4_tof_bank_poll(out);
    assert(!pair_ready[0] && !out[0].valid && !out[2].valid);
    assert(pair_ready[1] && out[1].valid);
    for (unsigned delayed_read = 0; delayed_read < 2; ++delayed_read) {
        begin_known_good_shot(last_bus0_sensor);
        fail_ready = last_bus0_sensor;
        r4_tof_bank_poll(out);
        assert(active_index == last_bus0_sensor && pair_ready[0]);
        // A retry can begin on time but finish its ready or data transaction too late.
        fail_ready = -1;
        clock_us = started_us + 179000;
        if (delayed_read == 0) ready_delay_us = 2000;
        else data_delay_us = 2000;
        r4_tof_bank_poll(out);
        assert(!pair_ready[0] && !out[0].valid && !out[2].valid);
        assert(pair_ready[1] && out[1].valid);
    }
#else
    begin_known_good_shot(2);
    fail_ready = 2;
    r4_tof_bank_poll(out);
    assert(!pair_ready[0] && !out[0].valid && !out[2].valid);
    assert(pair_ready[1] && out[1].valid);
#endif
}

static void test_measurement_status(void)
{
    fresh();
    r4_tof_sample_t out[R4_TOF_COUNT];
    r4_tof_bank_poll(out);
    for (unsigned i = 0; i < R4_TOF_COUNT; ++i) {
        assert(out[i].range_status == UINT8_MAX && !out[i].valid && out[i].completed_us == 0);
    }
    init_both();
    const uint8_t statuses[] = {1, 2, 4, 3, 5, UINT8_MAX, 0};
    for (unsigned i = 0; i < sizeof(statuses); ++i) {
        hw[0].range_status = statuses[i];
        polls(12);
        r4_tof_bank_poll(out);
        assert(out[0].completed_us > 0 && out[0].range_status == statuses[i]);
        assert(out[0].distance_mm == 60 && out[0].valid == (statuses[i] == 0));
        assert(pair_ready[0] && pair_ready[1]);
    }
    hw[0].distance_mm = 0;
    for (unsigned status = 0; status <= 1; ++status) {
        hw[0].range_status = status;
        polls(12);
        assert(!samples[0].valid && samples[0].distance_mm == 0);
        assert(samples[0].range_status == status && samples[0].completed_us > 0);
    }
    fail_ready = 0;
    polls(12);
    assert(!pair_ready[0] && pair_ready[1]);
    assert(samples[0].range_status == UINT8_MAX && samples[0].completed_us == 0);
    assert(samples[2].range_status == UINT8_MAX && samples[2].completed_us == 0);
}
#if R4_THREE_TOF_MOTOR_TEST
int main(void)
{
    test_measurement_status();
    test_ready_error_policy();
    unsigned tests = 2;
    for (unsigned mask = 0; mask < (1U << (R4_TOF_COUNT - expected_sensors)); ++mask) {
        fresh();
        for (unsigned i = expected_sensors; i < R4_TOF_COUNT; ++i)
            hw[i].present = (mask & (1U << (i - expected_sensors))) != 0;
        init_both();
        assert(pair_ready[0] && pair_ready[1] && live_handles == expected_sensors);
        assert(hw[0].cold_inits == 1 && hw[0].spad_reads == 1);
        assert(hw[0].address == 0x30 && hw[1].address == 0x30);
        if (expected_sensors > 2)
            assert(hw[2].cold_inits == 1 && hw[2].spad_reads == 1 && hw[2].address == 0x31);
        polls(45);
        for (unsigned i = 0; i < expected_sensors; ++i)
            assert(samples[i].valid && samples[i].distance_mm == 60 + i);
        for (unsigned i = expected_sensors; i < R4_TOF_COUNT; ++i) {
            assert(!hw[i].awake && !hw[i].releases && !hw[i].shots_started && !sensors[i]);
            assert(!samples[i].valid && samples[i].range_status == UINT8_MAX && samples[i].completed_us == 0);
        }
        ++tests;
    }
    for (unsigned missing = 0; missing < expected_sensors; ++missing) {
        fresh();
        hw[missing].present = false;
        init_both();
        polls(30);
        assert(!pair_ready[pair_of(missing)] && !samples[missing].valid);
        assert(pair_ready[1 - pair_of(missing)]);
        hw[missing].present = true;
        clock_us += 3000000;
        polls(40);
        assert(live_handles == expected_sensors);
        for (unsigned i = 0; i < expected_sensors; ++i) assert(samples[i].valid);
        ++tests;
    }
    fresh();
    hw[1].address = 0x30;
    hw[1].started = true;
    init_both();
    polls(30);
    assert(hw[1].reinit == 1 && samples[1].valid);
    ++tests;
    fresh();
    init_both();
    polls(30);
    fail_ready = 1;
    polls(12);
    assert(!pair_ready[1] && !samples[1].valid && live_handles == expected_sensors - 1);
    assert(pair_ready[0] && samples[0].valid && samples[last_bus0_sensor].valid);
    ++tests;
    for (unsigned i = expected_sensors; i < R4_TOF_COUNT; ++i) {
        fresh();
        wrong_io = (int)i;
        assert(r4_tof_bank_init() != ESP_OK && !initialized);
        ++tests;
    }
    fresh();
    printf("PASS %u bank scenarios, %u active sensors, inactive sensors held in shutdown throughout\n",
           tests, (unsigned)expected_sensors);
    return 0;
}
#else
int main(void){
 test_measurement_status(); test_ready_error_policy(); unsigned tests=2;
 fresh();init_both();assert(pair_ready[0]&&pair_ready[1]&&live_handles==4);assert(hw[0].address==0x30&&hw[1].address==0x30&&hw[2].address==0x31&&hw[3].address==0x31);polls(20);for(unsigned i=0;i<4;i++)assert(samples[i].valid);tests++;
 fresh();hw[1].address=0x30;hw[1].started=true;init_both();assert(pair_ready[1]&&hw[1].reinit==1);tests++;
 fresh();hw[0].present=false;init_both();assert(!pair_ready[0]&&pair_ready[1]&&hw[2].releases==0&&live_handles==2);tests++;
 fresh();hw[1].present=false;init_both();assert(pair_ready[0]&&!pair_ready[1]&&hw[3].releases==0&&live_handles==2);tests++;
 fresh();hw[2].present=false;init_both();assert(!pair_ready[0]&&pair_ready[1]&&live_handles==2);tests++;
 fresh();hw[0].model=0xab;init_both();assert(!pair_ready[0]&&hw[2].releases==0&&live_handles==2);tests++;
 fresh();hw[0].revision=0xff;init_both();assert(!pair_ready[0]&&hw[2].releases==0);tests++;
 fresh();hw[1].address=0x30;rogue_at29_bus=1;init_both();assert(!pair_ready[1]&&hw[3].releases==0);tests++;
 fresh();fail_address=0;init_both();assert(!pair_ready[0]&&hw[2].releases==0&&live_handles==2);tests++;
 fresh();fail_identity_after_address=0;init_both();assert(!pair_ready[0]&&hw[2].releases==0&&live_handles==2);tests++;
 fresh();fail_create=0;init_both();assert(!pair_ready[0]&&hw[2].releases==0&&live_handles==2);tests++;
 fresh();masked_error=0;init_both();assert(!pair_ready[0]&&hw[2].releases==0);tests++;
 fresh();init_both();polls(20);fail_ready=0;polls(12);assert(!pair_ready[0]&&!samples[0].valid&&!samples[2].valid&&live_handles==2);tests++;
 fresh();init_both();never_ready=0;polls(20);assert(!pair_ready[0]&&!samples[0].valid&&live_handles==2);tests++;
 fresh();hw[0].present=false;init_both();unsigned released=hw[0].releases;polls(30);assert(hw[0].releases==released);hw[0].present=true;clock_us+=3000000;polls(30);assert(pair_ready[0]&&live_handles==4);tests++;
 fresh();init_both();polls(20);int64_t stamp=samples[0].completed_us;r4_tof_sample_t out[4];r4_tof_bank_poll(out);assert(samples[0].completed_us==stamp);tests++;
 fresh();bus_create_fail=1;assert(r4_tof_bank_init()!=ESP_OK&&live_buses==0&&!initialized);bus_create_fail=-1;init_both();assert(live_buses==2);tests++;
 fresh();wrong_io=2;assert(r4_tof_bank_init()!=ESP_OK&&!initialized);tests++;
 fresh();hw[3].present=false;init_both();assert(!pair_ready[1]&&live_handles==2);for(unsigned n=0;n<20;n++){clock_us+=3000000;polls(2);assert(live_handles==2);}tests++;
 fresh();printf("PASS %u production-bank mock scenarios; no hardware/silicon emulation\n",tests);return 0;
}
#endif
#endif
