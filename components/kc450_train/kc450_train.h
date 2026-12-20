#pragma once

#include "esphome/core/defines.h"
#include "esphome/core/component.h"
#include "esphome/core/hal.h"
#include "esphome/core/helpers.h"
#include "esphome/core/log.h"

#ifdef USE_NUMBER
#include "esphome/components/number/number.h"
#endif
#ifdef USE_SELECT
#include "esphome/components/select/select.h"
#endif
#ifdef USE_BUTTON
#include "esphome/components/button/button.h"
#endif
#ifdef USE_SWITCH
#include "esphome/components/switch/switch.h"
#endif

#include <cstdint>
#include <cstddef>
#include <string>

namespace esphome {
namespace kc450_train {

class KC450TrainComponent : public Component {
 public:
  void setup() override;
  void loop() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::AFTER_BLUETOOTH; }

  void set_default_train_id(uint8_t b0, uint8_t b1, uint8_t b2) {
    this->default_id_[0] = b0;
    this->default_id_[1] = b1;
    this->default_id_[2] = b2;
    this->active_id_[0] = b0;
    this->active_id_[1] = b1;
    this->active_id_[2] = b2;
  }
  void set_ramp_time_ms(uint32_t ms) { this->ramp_time_ms_ = ms == 0 ? 1 : ms; }
  void set_deadband_ms(uint32_t ms) { this->deadband_ms_ = ms; }
  void set_idle_timeout_ms(uint32_t ms) { this->idle_timeout_ms_ = ms; }
  void set_ordered_throttle(bool enabled) { this->ordered_throttle_ = enabled; }

  void set_polarity_inverted(bool inverted);
  bool get_polarity_inverted() const { return this->polarity_inverted_; }
  int get_current_step() const { return this->current_step_; }
  int get_target_step() const { return this->target_step_; }
  bool is_broadcasting() const { return this->broadcasting_; }

  void connect(const std::string &train_id_hex = "");
  void set_speed(int speed, bool reverse, const std::string &train_id_hex = "");
  void set_reverse(bool reverse);
  bool get_reverse() const { return this->reverse_; }
  void stop();
  void set_target_throttle(int target, const std::string &train_id_hex = "");
  void emergency_stop(const std::string &train_id_hex = "");
  void stop_broadcast();

#ifdef USE_NUMBER
  void register_speed_number(number::Number *num) { this->speed_number_ = num; }
#endif
#ifdef USE_SELECT
  void register_direction_select(select::Select *sel) { this->direction_select_ = sel; }
#endif

  // Protocol helpers exposed as static methods for deterministic testing
  static uint8_t invert_8(uint8_t b);
  static uint16_t update_crc16(uint16_t crc, uint8_t b);
  static void whiten_lfsr(uint8_t *data, size_t len, uint8_t ctx);
  static size_t encode_frame(const uint8_t *payload, size_t plen, uint8_t *out);
  static uint8_t throttle_to_cmd(int throttle, bool ordered = true);
  static bool parse_train_id(const std::string &hex, uint8_t out[3]);

 protected:
  int max_step_() const { return this->ordered_throttle_ ? 14 : 100; }
  void apply_train_id_(const std::string &train_id_hex);
  void send_connect_frame_();
  void send_command_(uint8_t cmd);
  void send_payload_(const uint8_t *payload, size_t plen, const char *label);
  void advertise_raw_(const uint8_t *adv, size_t len);
  void restart_adv_params_();
  void request_speed_(int speed);
  void publish_speed_();
  void reset_motion_(uint32_t now);
  void advance_ramp_(uint32_t now);

  uint8_t default_id_[3]{0xBF, 0x7D, 0x35};
  uint8_t active_id_[3]{0xBF, 0x7D, 0x35};

  uint32_t ramp_time_ms_{1500};    // Full scale, independent of BLE update rate
  uint32_t deadband_ms_{250};       // 250ms zero-crossing polarity reversal pause
  uint32_t idle_timeout_ms_{60000}; // stop advertising 60s after settling at 0

  int current_step_{0};
  int target_step_{0};
  int ramp_start_step_{0};
  int stopped_from_{0};
  bool reverse_{false};
  bool polarity_inverted_{false};
  bool ordered_throttle_{true};
  bool broadcasting_{false};
  bool connecting_{false};
  bool reassert_adv_params_{false};

  uint8_t last_adv_[31]{};
  size_t last_adv_len_{0};
  uint32_t last_adv_ms_{0};

  uint32_t connect_until_ms_{0};
  uint32_t ramp_started_ms_{0};
  uint32_t ramp_delay_ms_{0};
  uint32_t last_update_ms_{0};
  uint32_t stopped_at_ms_{0};
  uint32_t idle_since_ms_{0};
  uint32_t estop_hold_until_ms_{0};
  uint32_t api_disc_since_ms_{0};

#ifdef USE_NUMBER
  number::Number *speed_number_{nullptr};
#endif
#ifdef USE_SELECT
  select::Select *direction_select_{nullptr};
#endif
};

#ifdef USE_NUMBER
class KC450SpeedNumber : public number::Number, public Component {
 public:
  void set_parent(KC450TrainComponent *parent) {
    this->parent_ = parent;
    if (parent != nullptr) {
      parent->register_speed_number(this);
    }
  }
  void setup() override { this->publish_state(0); }

 protected:
  void control(float value) override {
    if (this->parent_ != nullptr) {
      this->parent_->set_speed(static_cast<int>(value), this->parent_->get_reverse());
    }
  }
  KC450TrainComponent *parent_{nullptr};
};
#endif

#ifdef USE_SELECT
class KC450DirectionSelect : public select::Select, public Component {
 public:
  void set_parent(KC450TrainComponent *parent) {
    this->parent_ = parent;
    parent->register_direction_select(this);
  }
  void setup() override { this->publish_state("Forward"); }

 protected:
  void control(const std::string &value) override { this->parent_->set_reverse(value == "Reverse"); }
  KC450TrainComponent *parent_{nullptr};
};
#endif

#ifdef USE_BUTTON
enum KC450ButtonAction : uint8_t {
  KC450_BUTTON_CONNECT = 0,
  KC450_BUTTON_EMERGENCY_STOP = 1,
  KC450_BUTTON_STOP_BROADCAST = 2,
  KC450_BUTTON_STOP = 3,
};

class KC450ActionButton : public button::Button, public Component {
 public:
  void set_parent(KC450TrainComponent *parent) { this->parent_ = parent; }
  void set_action(KC450ButtonAction action) { this->action_ = action; }

 protected:
  void press_action() override {
    if (this->parent_ == nullptr) return;
    switch (this->action_) {
      case KC450_BUTTON_CONNECT:
        this->parent_->connect();
        break;
      case KC450_BUTTON_STOP:
        this->parent_->stop();
        break;
      case KC450_BUTTON_EMERGENCY_STOP:
        this->parent_->emergency_stop();
        break;
      case KC450_BUTTON_STOP_BROADCAST:
        this->parent_->stop_broadcast();
        break;
    }
  }
  KC450TrainComponent *parent_{nullptr};
  KC450ButtonAction action_{KC450_BUTTON_EMERGENCY_STOP};
};
#endif

#ifdef USE_SWITCH
class KC450PolaritySwitch : public switch_::Switch, public Component {
 public:
  void set_parent(KC450TrainComponent *parent) { this->parent_ = parent; }
  void setup() override {
    bool initial = this->get_initial_state_with_restore_mode().value_or(false);
    this->write_state(initial);
  }

 protected:
  void write_state(bool state) override {
    if (this->parent_ != nullptr) {
      this->parent_->set_polarity_inverted(state);
    }
    this->publish_state(state);
  }
  KC450TrainComponent *parent_{nullptr};
};
#endif

}  // namespace kc450_train
}  // namespace esphome
