// Local substitutes for the ESPHome loop, API and ESP-IDF advertising functions.
#include <cassert>
#include <cstdint>
#include <vector>

#define USE_API
#define USE_ESP32
#define USE_ESP32_BLE_ADVERTISING
#define ESP_LOGCONFIG(...) ((void) 0)
#define ESP_LOGD(...) ((void) 0)
#define ESP_LOGE(...) ((void) 0)
#define ESP_LOGI(...) ((void) 0)
#define ESP_LOGW(...) ((void) 0)

static uint32_t now = 1000;
uint32_t millis() { return now; }

namespace esphome {
struct Component {
  virtual void setup() {}
  virtual void dump_config() {}
  virtual float get_setup_priority() const { return 0; }
  virtual void loop() {}
};
namespace setup_priority {
constexpr float AFTER_BLUETOOTH = 300;
}
namespace api {
struct Server {
  bool connected = true;
  bool is_connected() const { return connected; }
};
Server server;
Server *global_api_server = &server;
}
}  // namespace esphome

static std::vector<uint8_t> adv;
static bool advertising = false;
static uint32_t adv_config_count = 0;
static uint32_t adv_start_count = 0;
using esp_err_t = int;
constexpr int ESP_OK = 0, ESP_BLUEDROID_STATUS_ENABLED = 1;
constexpr int ADV_TYPE_NONCONN_IND = 3, BLE_ADDR_TYPE_PUBLIC = 0, ADV_CHNL_37 = 1;
constexpr int ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY = 0;
struct esp_ble_adv_params_t {
  int adv_int_min, adv_int_max, adv_type, own_addr_type, peer_addr_type, channel_map, adv_filter_policy;
};
int esp_bluedroid_get_status() { return ESP_BLUEDROID_STATUS_ENABLED; }
int esp_ble_gap_config_adv_data_raw(uint8_t *bytes, uint32_t len) {
  adv.assign(bytes, bytes + len);
  ++adv_config_count;
  return ESP_OK;
}
int esp_ble_gap_start_advertising(esp_ble_adv_params_t *params) {
  assert(params->adv_int_min == 0x20 && params->adv_int_max == 0x20);
  assert(params->channel_map == ADV_CHNL_37 && params->adv_type == ADV_TYPE_NONCONN_IND);
  advertising = true;
  ++adv_start_count;
  return ESP_OK;
}
int esp_ble_gap_stop_advertising() {
  advertising = false;
  return ESP_OK;
}

#include "kc450_train.cpp"

using Train = esphome::kc450_train::KC450TrainComponent;

// In the existing 28-byte layout, byte 19 is bit-reversed and XORed with 0x94.
static uint8_t command() {
  assert(adv.size() == 28);
  return Train::invert_8(adv[19] ^ 0x94);
}

static void advance(Train &train, uint32_t ms) {
  now += ms;
  train.loop();
}

static void test_encoding() {
  Train train;
  train.set_ordered_throttle(false);
  train.connect();
  // Reference packets from the original v1.0 firmware, including both CRC bytes.
  assert(adv == std::vector<uint8_t>({2,1,6,2,10,0,19,3,0xc8,0x19,0x01,0xb4,0x30,0x42,0x27,0xfa,
                                     0x3a,0x81,0xc2,0x14,0x3e,0x8a,0xed,0x7b,0x2c,0x3a}));
  advance(train, 2999);
  assert(adv.size() == 26);
  advance(train, 1);
  assert(adv == std::vector<uint8_t>({2,1,6,2,10,0,21,3,0xc8,0x19,0x01,0xb4,0x30,0x42,0x27,0xfa,
                                     0x7a,0x81,0xc2,0x94,0xbe,0x0a,0xed,0x39,0x35,0x81,0x64,0x26}));
  train.set_target_throttle(7);
  advance(train, 105);
  assert(adv == std::vector<uint8_t>({2,1,6,2,10,0,21,3,0xc8,0x19,0x01,0xb4,0x30,0x42,0x27,0xfa,
                                     0x7a,0x81,0xc2,0x64,0xbe,0x0a,0xed,0x39,0x35,0x81,0x35,0xb1}));
  train.set_target_throttle(-99);
  assert(train.get_target_step() == -7);
  train.emergency_stop();
  for (bool reverse : {false, true}) {
    for (int speed = 0; speed <= 100; ++speed) {
      train.set_speed(speed, reverse);
      advance(train, 1500);
      assert(command() == (speed == 0 ? 0 : 2 * speed + !reverse));
    }
    train.stop();
    advance(train, 1500);
    assert(command() == 0);
  }
  train.set_speed(101, true);
  assert(train.get_target_step() == -100);
  train.set_speed(-1, false);
  assert(train.get_target_step() == 0);
}

static void test_ordered_throttle() {
  // Default 14-step ascending order assuming 0x20 (+16 raw) adds one step above each tier.
  constexpr uint8_t forward[] = {
      0x00, 0x09, 0x29, 0x05, 0x25, 0x0D, 0x2D, 0x03, 0x23, 0x0B, 0x2B, 0x07, 0x27, 0x0F, 0x2F,
  };
  for (bool reverse : {false, true}) {
    Train train;  // ordered_throttle defaults to true
    auto expected = [&](int step) {
      return step == 0 ? 0 : forward[step] - reverse;
    };
    for (int step = 0; step <= 14; ++step) {
      train.set_speed(step, reverse);
      advance(train, 120);
      assert(command() == expected(step));
    }
    // Clamps above 14 in ordered mode.
    train.set_speed(100, reverse);
    assert(train.get_target_step() == (reverse ? -14 : 14));
    train.stop();
    for (int i = 1; i <= 14; ++i) {
      advance(train, 108);
      assert(command() == expected(14 - i));
    }
    assert(command() == 0);
    // Legacy signed -7..+7 API keeps exact original command bytes.
    for (int raw = 1; raw <= 7; ++raw) {
      train.set_target_throttle(reverse ? -raw : raw);
      advance(train, 1500);
      assert(command() == (raw * 2 + !reverse));
    }
    train.set_speed(14, !reverse);
    advance(train, 1500);
    assert(command() == 0);
    advance(train, 249);
    assert(command() == 0);
    advance(train, 109);
    assert(command() == (reverse ? 0x09 : 0x08));
    train.emergency_stop();
    assert(command() == 0);
  }
}

static void test_ramp() {
  Train train;
  now = UINT32_MAX - 500;  // Exercise millis() rollover as well.
  train.set_speed(14, false);
  advance(train, 750);
  assert(train.get_current_step() == 7);
  advance(train, 750);
  assert(command() == 0x2f);
  train.set_reverse(true);
  advance(train, 2300);  // Even a late loop must transmit zero before reversing.
  assert(command() == 0);
  advance(train, 249);
  assert(command() == 0);
  advance(train, 751);
  assert(train.get_current_step() == -7);
  advance(train, 750);
  assert(command() == 0x2e);
  train.set_polarity_inverted(true);
  assert(train.get_reverse() && train.get_target_step() == 14);
  advance(train, 750);
  assert(train.get_current_step() == -7);
  train.stop();
  advance(train, 750);
  train.set_speed(2, true);
  advance(train, 249);
  assert(command() == 0);
  advance(train, 220);
  assert(command() == 0x29);
  train.set_speed(14, true);
  advance(train, 325);
  assert(train.get_current_step() == 5);
  train.emergency_stop();
  assert(command() == 0 && train.get_target_step() == 0);
  advance(train, 2999);
  assert(advertising && command() == 0);
  advance(train, 1);
  assert(!advertising);
}

static void test_disconnect() {
  Train train;
  train.set_speed(14, false, "AA:BB:CC");
  advance(train, 1500);
  const auto first = adv;
  esphome::api::server.connected = false;
  advance(train, 1);
  advance(train, 4999);
  assert(train.get_target_step() == 14);
  advance(train, 1);
  assert(train.get_target_step() == 0);
  advance(train, 750);
  assert(train.get_current_step() == 7);
  advance(train, 750);
  assert(command() == 0);
  assert(std::equal(first.begin() + 16, first.begin() + 19, adv.begin() + 16));
  advance(train, 59999);
  assert(advertising);
  advance(train, 1);
  assert(!advertising);
}

static void test_keepalive() {
  esphome::api::server.connected = true;
  Train train;
  train.set_speed(4, false);
  advance(train, 1500);
  assert(command() == 0x25);
  // First 25ms tick after send reasserts 20ms/CH37 params without rewriting raw data.
  const uint32_t cfg0 = adv_config_count;
  const uint32_t start0 = adv_start_count;
  advance(train, 25);
  assert(adv_config_count == cfg0 && adv_start_count == start0 + 1);
  // Simulate a co-located beacon stomping adv data: keepalive restores it within 400ms.
  adv.assign(30, 0xAA);
  advance(train, 375);
  assert(adv_config_count == cfg0 + 1 && command() == 0x25);
  // Multiple seconds of continuous drive keep refreshing every 400ms.
  const uint32_t cfg1 = adv_config_count;
  for (int i = 0; i < 40; ++i) {
    advance(train, 100);
  }
  assert(adv_config_count >= cfg1 + 9 && command() == 0x25);
  // Once stopped and settled at idle zero, keepalive does not stomp other advertisers.
  train.stop();
  advance(train, 1500);
  assert(command() == 0);
  advance(train, 25);
  const uint32_t cfg_idle = adv_config_count;
  for (int i = 0; i < 20; ++i) {
    advance(train, 100);
  }
  assert(adv_config_count == cfg_idle);
  train.emergency_stop();
  const uint32_t cfg_estop = adv_config_count;
  advance(train, 400);
  assert(adv_config_count == cfg_estop + 1 && command() == 0);
}

int main() {
  test_encoding();
  test_ordered_throttle();
  test_ramp();
  test_disconnect();
  test_keepalive();
}
