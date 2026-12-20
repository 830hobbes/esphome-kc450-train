#include "kc450_train.h"

#ifdef USE_API
#include "esphome/components/api/api_server.h"
#endif

#ifdef USE_ESP32
#include <esp_bt.h>
#include <esp_bt_main.h>
#include <esp_err.h>
#include <esp_gap_ble_api.h>
#endif

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>

namespace esphome {
namespace kc450_train {

static const char *const TAG = "kc450_train";

static constexpr uint8_t BLE_CH37_CTX = 0x53;       // BLE channel 37 pre-whitening LFSR state
static constexpr uint8_t XN297_SCRAMBLE_CTX = 0x7F; // XN297 scrambler LFSR state
static constexpr size_t FRAME_PDU_OFFSET = 16;      // BLE PDU byte offset (AD byte 8)
static constexpr uint8_t ADDR_ON_AIR[5] = {0xC5, 0xC4, 0xC3, 0xC2, 0xC1};
// Leave time for a 20 ms advertising event before replacing intermediate data.
static constexpr uint32_t RAMP_UPDATE_MS = 40;
// Re-assert the active train advertisement periodically so co-located BLE
// advertisers (e.g. esp32_ble_beacon) or proxy activity cannot starve the train.
static constexpr uint32_t ADV_KEEPALIVE_MS = 400;
static constexpr uint32_t ADV_REASSERT_PARAMS_MS = 25;
static constexpr uint32_t CONNECT_DURATION_MS = 3000;
static constexpr uint32_t ESTOP_HOLD_MS = 3000;
static constexpr uint32_t API_DISCONNECT_STOP_MS = 5000;
// The three magnitude bits of the original commands arrive in reverse order.
// This permutation is its own inverse, so it also decodes the signed legacy API.
static constexpr uint8_t REVERSE_3[8] = {0, 4, 2, 6, 1, 5, 3, 7};
// Ordered 14-step table assuming command bit 0x20 (+16 raw) adds one
// intermediate step above each of the seven primary magnitude levels.
static constexpr int MAX_ORDERED_STEP = 14;
static constexpr int MAX_RAW_STEP = 100;
static constexpr uint8_t ORDERED_14[15] = {
    0, 4, 20, 2, 18, 6, 22, 1, 17, 5, 21, 3, 19, 7, 23,
};

void KC450TrainComponent::setup() {
  ESP_LOGCONFIG(TAG, "KC450 Train Transmitter initialized (default ID %02X:%02X:%02X)",
                this->default_id_[0], this->default_id_[1], this->default_id_[2]);
}

void KC450TrainComponent::dump_config() {
  ESP_LOGCONFIG(TAG, "KC450 Train Transmitter:");
  ESP_LOGCONFIG(TAG, "  Throttle mapping: %s", this->ordered_throttle_ ? "ordered 14 levels" : "experimental raw");
  ESP_LOGCONFIG(TAG, "  Default Train ID: %02X:%02X:%02X",
                this->default_id_[0], this->default_id_[1], this->default_id_[2]);
  ESP_LOGCONFIG(TAG, "  Full-scale ramp: %u ms", static_cast<unsigned>(this->ramp_time_ms_));
  ESP_LOGCONFIG(TAG, "  Zero-Crossing Deadband: %u ms", static_cast<unsigned>(this->deadband_ms_));
  ESP_LOGCONFIG(TAG, "  Idle BLE Auto-Shutoff: %u ms", static_cast<unsigned>(this->idle_timeout_ms_));
}

uint8_t KC450TrainComponent::invert_8(uint8_t b) {
  b = ((b & 0xF0) >> 4) | ((b & 0x0F) << 4);
  b = ((b & 0xCC) >> 2) | ((b & 0x33) << 2);
  b = ((b & 0xAA) >> 1) | ((b & 0x55) << 1);
  return b;
}

uint16_t KC450TrainComponent::update_crc16(uint16_t crc, uint8_t b) {
  crc ^= static_cast<uint16_t>(b) << 8;
  for (int i = 0; i < 8; i++) {
    crc = (crc & 0x8000) ? ((crc << 1) ^ 0x1021) : (crc << 1);
  }
  return crc;
}

void KC450TrainComponent::whiten_lfsr(uint8_t *data, size_t len, uint8_t ctx) {
  for (size_t i = 0; i < len; i++) {
    uint8_t b = data[i];
    uint8_t out = 0;
    for (int bit = 0; bit < 8; bit++) {
      uint8_t msb = (ctx >> 6) & 1;
      out |= (((b >> bit) & 1) ^ msb) << bit;
      uint8_t next = (ctx << 1) & 0x7F;
      if (msb) {
        next ^= 0x11;
      }
      ctx = next;
    }
    data[i] = out;
  }
}

size_t KC450TrainComponent::encode_frame(const uint8_t *payload, size_t plen, uint8_t *out) {
  uint8_t frame[5 + 16 + 2];
  if (plen > 16) {
    plen = 16;
  }
  memcpy(frame, ADDR_ON_AIR, 5);
  memcpy(frame + 5, payload, plen);
  size_t n = 5 + plen;
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < n; i++) {
    crc = update_crc16(crc, frame[i]);
  }
  crc ^= 0xFFFF;
  frame[n++] = static_cast<uint8_t>(crc >> 8);
  frame[n++] = static_cast<uint8_t>(crc & 0xFF);

  uint8_t work[FRAME_PDU_OFFSET + 3 + sizeof(frame)];
  memset(work, 0, sizeof(work));
  work[FRAME_PDU_OFFSET + 0] = invert_8(0x71);
  work[FRAME_PDU_OFFSET + 1] = invert_8(0x0F);
  work[FRAME_PDU_OFFSET + 2] = invert_8(0x55);
  for (size_t i = 0; i < n; i++) {
    work[FRAME_PDU_OFFSET + 3 + i] = invert_8(frame[i]);
  }
  whiten_lfsr(&work[FRAME_PDU_OFFSET + 3], n, XN297_SCRAMBLE_CTX);
  whiten_lfsr(work, FRAME_PDU_OFFSET + 3 + n, BLE_CH37_CTX);
  memcpy(out, &work[FRAME_PDU_OFFSET], 3 + n);
  return 3 + n;
}

uint8_t KC450TrainComponent::throttle_to_cmd(int throttle, bool ordered) {
  const int max_step = ordered ? MAX_ORDERED_STEP : MAX_RAW_STEP;
  const int limited = std::clamp(throttle, -max_step, max_step);
  int magnitude = std::abs(limited);
  if (ordered) {
    magnitude = ORDERED_14[magnitude];
  }
  return static_cast<uint8_t>((magnitude << 1) | (limited > 0 ? 1 : 0));
}

bool KC450TrainComponent::parse_train_id(const std::string &hex, uint8_t out[3]) {
  uint8_t bytes[3] = {0, 0, 0};
  size_t count = 0;
  int hi = -1;
  for (char c : hex) {
    int v = -1;
    if (c >= '0' && c <= '9') {
      v = c - '0';
    } else if (c >= 'a' && c <= 'f') {
      v = c - 'a' + 10;
    } else if (c >= 'A' && c <= 'F') {
      v = c - 'A' + 10;
    } else if (c == ':' || c == '-' || c == ' ') {
      continue;
    } else {
      return false;
    }
    if (hi < 0) {
      hi = v;
    } else {
      if (count >= 3) {
        return false;
      }
      bytes[count++] = static_cast<uint8_t>((hi << 4) | v);
      hi = -1;
    }
  }
  if (hi >= 0 || count != 3) {
    return false;
  }
  out[0] = bytes[0];
  out[1] = bytes[1];
  out[2] = bytes[2];
  return true;
}

void KC450TrainComponent::apply_train_id_(const std::string &train_id_hex) {
  if (train_id_hex.empty()) {
    memcpy(this->active_id_, this->default_id_, 3);
    return;
  }
  uint8_t parsed[3];
  if (parse_train_id(train_id_hex, parsed)) {
    memcpy(this->active_id_, parsed, 3);
  } else {
    ESP_LOGW(TAG, "Ignoring invalid train_id '%s', keeping %02X:%02X:%02X",
             train_id_hex.c_str(), this->active_id_[0], this->active_id_[1], this->active_id_[2]);
  }
}

void KC450TrainComponent::advertise_raw_(const uint8_t *adv, size_t len) {
  if (len > sizeof(this->last_adv_)) {
    len = sizeof(this->last_adv_);
  }
  if (adv != this->last_adv_) {
    memmove(this->last_adv_, adv, len);
  }
  this->last_adv_len_ = len;
  this->last_adv_ms_ = millis();
#ifdef USE_ESP32
  if (esp_bluedroid_get_status() != ESP_BLUEDROID_STATUS_ENABLED) {
    ESP_LOGW(TAG, "Bluedroid stack not yet enabled; skipping BLE TX");
    return;
  }

  esp_ble_adv_params_t adv_params{};
  adv_params.adv_int_min = 0x20;  // 20 ms
  adv_params.adv_int_max = 0x20;  // 20 ms
  adv_params.adv_type = ADV_TYPE_NONCONN_IND;
  adv_params.own_addr_type = BLE_ADDR_TYPE_PUBLIC;
  adv_params.peer_addr_type = BLE_ADDR_TYPE_PUBLIC;
  adv_params.channel_map = ADV_CHNL_37;
  adv_params.adv_filter_policy = ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY;

  if (this->broadcasting_) {
    esp_ble_gap_stop_advertising();
  }

  esp_err_t err = esp_ble_gap_config_adv_data_raw(this->last_adv_, static_cast<uint32_t>(len));
  if (err != ESP_OK) {
    ESP_LOGW(TAG, "esp_ble_gap_config_adv_data_raw failed: %s", esp_err_to_name(err));
    this->broadcasting_ = false;
    return;
  }
  err = esp_ble_gap_start_advertising(&adv_params);
  if (err != ESP_OK) {
    ESP_LOGW(TAG, "esp_ble_gap_start_advertising failed: %s", esp_err_to_name(err));
    this->broadcasting_ = false;
    return;
  }
  this->broadcasting_ = true;
#ifdef USE_ESP32_BLE_ADVERTISING
  // Co-located advertisers such as esp32_ble_beacon react to
  // ESP_GAP_BLE_ADV_DATA_RAW_SET_COMPLETE_EVT by restarting advertising with
  // their own slower interval and channel map; reassert our params shortly
  // afterward without re-triggering the raw-data event.
  this->reassert_adv_params_ = true;
#endif
#else
  (void) adv;
  (void) len;
#endif
}

void KC450TrainComponent::restart_adv_params_() {
  this->reassert_adv_params_ = false;
#ifdef USE_ESP32
  if (!this->broadcasting_ || esp_bluedroid_get_status() != ESP_BLUEDROID_STATUS_ENABLED) {
    return;
  }
  esp_ble_adv_params_t adv_params{};
  adv_params.adv_int_min = 0x20;  // 20 ms
  adv_params.adv_int_max = 0x20;  // 20 ms
  adv_params.adv_type = ADV_TYPE_NONCONN_IND;
  adv_params.own_addr_type = BLE_ADDR_TYPE_PUBLIC;
  adv_params.peer_addr_type = BLE_ADDR_TYPE_PUBLIC;
  adv_params.channel_map = ADV_CHNL_37;
  adv_params.adv_filter_policy = ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY;

  esp_ble_gap_stop_advertising();
  esp_err_t err = esp_ble_gap_start_advertising(&adv_params);
  if (err != ESP_OK) {
    ESP_LOGW(TAG, "esp_ble_gap_start_advertising (reassert) failed: %s", esp_err_to_name(err));
    this->broadcasting_ = false;
  }
#endif
}

void KC450TrainComponent::send_payload_(const uint8_t *payload, size_t plen, const char *label) {
  uint8_t frame[31];
  size_t flen = encode_frame(payload, plen, frame);
  if (8 + flen > 31) {
    ESP_LOGE(TAG, "Encoded payload exceeds 31-byte BLE ADV limit (%u)", static_cast<unsigned>(8 + flen));
    return;
  }
  uint8_t adv[31];
  const uint8_t hdr[8] = {
      0x02, 0x01, 0x06,                        // Flags
      0x02, 0x0A, 0x00,                        // TX power filler
      static_cast<uint8_t>(flen + 1), 0x03,    // 16-bit UUID list carrying XN297 frame
  };
  memcpy(adv, hdr, 8);
  memcpy(adv + 8, frame, flen);
  this->advertise_raw_(adv, 8 + flen);

  (void) label;
  ESP_LOGD(TAG, "TX %s [%02X:%02X:%02X] (%u bytes)",
           label, this->active_id_[0], this->active_id_[1], this->active_id_[2],
           static_cast<unsigned>(8 + flen));
}

void KC450TrainComponent::send_connect_frame_() {
  const uint8_t payload[8] = {
      0xBD, this->active_id_[1], this->active_id_[2],
      0x01, 0x01, 0x01, 0x00, 0x42,
  };
  this->send_payload_(payload, sizeof(payload), "CONNECT");
}

void KC450TrainComponent::send_command_(uint8_t cmd) {
  const uint8_t payload[10] = {
      this->active_id_[0], this->active_id_[1], this->active_id_[2], cmd,
      0x00, 0x00, 0x00, 0x00, 0x00, 0x40,
  };
  char label[16];
  snprintf(label, sizeof(label), "CMD 0x%02X", cmd);
  this->send_payload_(payload, sizeof(payload), label);
}

void KC450TrainComponent::publish_speed_() {
#ifdef USE_NUMBER
  if (this->speed_number_ != nullptr)
    this->speed_number_->publish_state(static_cast<float>(std::abs(this->target_step_)));
#endif
#ifdef USE_SELECT
  if (this->direction_select_ != nullptr)
    this->direction_select_->publish_state(this->reverse_ ? "Reverse" : "Forward");
#endif
}

void KC450TrainComponent::reset_motion_(uint32_t now) {
  if (this->current_step_ != 0) {
    this->stopped_from_ = this->current_step_;
    this->stopped_at_ms_ = now;
  }
  this->current_step_ = 0;
  this->target_step_ = 0;
  this->connecting_ = false;
  this->estop_hold_until_ms_ = 0;
  this->api_disc_since_ms_ = 0;
  this->idle_since_ms_ = now;
  this->publish_speed_();
}

void KC450TrainComponent::connect(const std::string &train_id_hex) {
  this->apply_train_id_(train_id_hex);
  const uint32_t now = millis();
  this->reset_motion_(now);
  this->connecting_ = true;
  this->connect_until_ms_ = now + CONNECT_DURATION_MS;
  this->send_connect_frame_();
  ESP_LOGI(TAG, "Connecting to train %02X:%02X:%02X for 3000ms",
           this->active_id_[0], this->active_id_[1], this->active_id_[2]);
}

void KC450TrainComponent::set_speed(int speed, bool reverse, const std::string &train_id_hex) {
  this->apply_train_id_(train_id_hex);
  this->reverse_ = reverse;
  this->request_speed_(std::clamp(speed, 0, this->max_step_()));
}

void KC450TrainComponent::set_target_throttle(int target, const std::string &train_id_hex) {
  // Keep the existing signed API's command bytes, including its saturation at +/-7.
  target = std::clamp(target, -7, 7);
  const int raw = std::abs(target);
  const int speed = this->ordered_throttle_ ? (raw == 0 ? 0 : REVERSE_3[raw] * 2 - 1) : raw;
  this->set_speed(speed, target == 0 ? this->reverse_ : target < 0, train_id_hex);
}

void KC450TrainComponent::stop() {
  // Keep the active ID, even if it was supplied by HA and differs from the default.
  this->request_speed_(0);
}

void KC450TrainComponent::set_reverse(bool reverse) {
  this->reverse_ = reverse;
  if (this->target_step_ != 0)
    this->request_speed_(std::abs(this->target_step_));
  else
    this->publish_speed_();
}

void KC450TrainComponent::set_polarity_inverted(bool inverted) {
  if (this->polarity_inverted_ == inverted) return;
  this->polarity_inverted_ = inverted;
  if (this->target_step_ != 0)
    this->request_speed_(std::abs(this->target_step_));
}

void KC450TrainComponent::request_speed_(int speed) {
  const bool backwards = this->reverse_ != this->polarity_inverted_;
  const int target = backwards ? -speed : speed;
  const uint32_t now = millis();
  this->connecting_ = false;
  this->estop_hold_until_ms_ = 0;
  ESP_LOGI(TAG, "Requested throttle=%d effective=%s target CMD=0x%02X", speed,
           speed == 0 ? "stop" : (backwards ? "reverse" : "forward"), throttle_to_cmd(target, this->ordered_throttle_));

  if (target != this->target_step_) {
    this->target_step_ = target;
    this->ramp_start_step_ = this->current_step_;
    this->ramp_started_ms_ = now;
    this->ramp_delay_ms_ = 0;
    // Also protect reversals made via separate Stop and Speed commands.
    const uint32_t stationary_ms = now - this->stopped_at_ms_;
    if (this->current_step_ == 0 && target * this->stopped_from_ < 0 && stationary_ms < this->deadband_ms_)
      this->ramp_delay_ms_ = this->deadband_ms_ - stationary_ms;
  }
  if (this->current_step_ == target) {
    this->send_command_(throttle_to_cmd(target, this->ordered_throttle_));
    if (target == 0) this->idle_since_ms_ = now;
  }
  this->publish_speed_();
}

void KC450TrainComponent::advance_ramp_(uint32_t now) {
  const uint32_t elapsed = now - this->ramp_started_ms_;
  if (elapsed < this->ramp_delay_ms_) return;
  // A reversal has two independent legs. Always transmit and hold a real zero,
  // even when the main loop runs late enough to skip across it.
  const int start = this->ramp_start_step_;
  const int end = start * this->target_step_ < 0 ? 0 : this->target_step_;
  const uint32_t travel_ms = std::min(elapsed - this->ramp_delay_ms_, this->ramp_time_ms_);
  const int distance = static_cast<int>((static_cast<uint64_t>(this->max_step_()) * travel_ms) / this->ramp_time_ms_);
  const int next = start + std::clamp(end - start, -distance, distance);
  if (next == this->current_step_) return;
  if (next != end && now - this->last_update_ms_ < RAMP_UPDATE_MS) return;

  if (next == 0) {
    this->stopped_from_ = this->current_step_;
    this->stopped_at_ms_ = now;
    this->idle_since_ms_ = now;
    this->ramp_start_step_ = 0;
    this->ramp_started_ms_ = now;
    this->ramp_delay_ms_ = this->deadband_ms_;
  }
  const uint8_t previous_cmd = throttle_to_cmd(this->current_step_, this->ordered_throttle_);
  const uint8_t next_cmd = throttle_to_cmd(next, this->ordered_throttle_);
  this->current_step_ = next;
  // Let an unchanged advertisement run. Always reissue the final target.
  if (previous_cmd == next_cmd && next != end) return;
  this->last_update_ms_ = now;
  this->send_command_(next_cmd);
}

void KC450TrainComponent::emergency_stop(const std::string &train_id_hex) {
  this->apply_train_id_(train_id_hex);
  const uint32_t now = millis();
  this->reset_motion_(now);
  this->estop_hold_until_ms_ = now + ESTOP_HOLD_MS;
  this->send_command_(0x00);
  ESP_LOGW(TAG, "EMERGENCY STOP -> 0x00");
}

void KC450TrainComponent::stop_broadcast() {
#ifdef USE_ESP32
  if (this->broadcasting_ && esp_bluedroid_get_status() == ESP_BLUEDROID_STATUS_ENABLED)
    esp_ble_gap_stop_advertising();
#endif
  this->broadcasting_ = false;
  this->reassert_adv_params_ = false;
  this->last_adv_len_ = 0;
  this->reset_motion_(millis());
  ESP_LOGI(TAG, "BLE train broadcast stopped (airtime yielded to proxy)");
}

void KC450TrainComponent::loop() {
  const uint32_t now = millis();
#ifdef USE_API
  if (this->target_step_ != 0 && api::global_api_server != nullptr && !api::global_api_server->is_connected()) {
    if (this->api_disc_since_ms_ == 0) {
      this->api_disc_since_ms_ = now;
    } else if (now - this->api_disc_since_ms_ >= API_DISCONNECT_STOP_MS) {
      ESP_LOGW(TAG, "Home Assistant API disconnected for 5s, ramping to stop");
      this->stop();
    }
  } else {
    this->api_disc_since_ms_ = 0;
  }
#endif

  if (this->broadcasting_ && this->reassert_adv_params_ && now - this->last_adv_ms_ >= ADV_REASSERT_PARAMS_MS) {
    this->restart_adv_params_();
  }

  if (this->connecting_) {
    if (static_cast<int32_t>(now - this->connect_until_ms_) >= 0) {
      this->connecting_ = false;
      this->idle_since_ms_ = now;
      this->send_command_(0x00);
    } else if (this->broadcasting_ && this->last_adv_len_ > 0 && now - this->last_adv_ms_ >= ADV_KEEPALIVE_MS) {
      this->advertise_raw_(this->last_adv_, this->last_adv_len_);
    }
    return;
  }

  if (this->current_step_ != this->target_step_) {
    this->advance_ramp_(now);
    if (this->broadcasting_ && this->last_adv_len_ > 0 && now - this->last_adv_ms_ >= ADV_KEEPALIVE_MS) {
      this->advertise_raw_(this->last_adv_, this->last_adv_len_);
    }
    return;
  }

  if (this->broadcasting_ && this->current_step_ != 0 && this->last_adv_len_ > 0 &&
      now - this->last_adv_ms_ >= ADV_KEEPALIVE_MS) {
    this->advertise_raw_(this->last_adv_, this->last_adv_len_);
  }

  if (this->broadcasting_ && this->current_step_ == 0) {
    if (this->estop_hold_until_ms_ != 0) {
      if (static_cast<int32_t>(now - this->estop_hold_until_ms_) >= 0) {
        this->stop_broadcast();
      } else if (this->last_adv_len_ > 0 && now - this->last_adv_ms_ >= ADV_KEEPALIVE_MS) {
        this->advertise_raw_(this->last_adv_, this->last_adv_len_);
      }
    } else if (this->idle_timeout_ms_ > 0 && now - this->idle_since_ms_ >= this->idle_timeout_ms_) {
      this->stop_broadcast();
    }
  }
}

}  // namespace kc450_train
}  // namespace esphome
