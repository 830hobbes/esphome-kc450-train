import re
import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.const import CONF_ID

DEPENDENCIES = ["esp32"]
AUTO_LOAD = ["esp32_ble"]

CONF_KC450_TRAIN_ID = "kc450_train_id"
CONF_TRAIN_ID = "train_id"
CONF_RAMP_TIME = "ramp_time"
CONF_DEADBAND_TIME = "deadband_time"
CONF_IDLE_TIMEOUT = "idle_timeout"
CONF_ORDERED_THROTTLE = "ordered_throttle"

kc450_train_ns = cg.esphome_ns.namespace("kc450_train")
KC450TrainComponent = kc450_train_ns.class_("KC450TrainComponent", cg.Component)
ORDERED_THROTTLE_BY_ID: dict[str, bool] = {}

_TRAIN_ID_RE = re.compile(r"^[0-9A-Fa-f]{2}(?:[:-]?[0-9A-Fa-f]{2}){2}$")


def validate_train_id(value):
    value = cv.string(value).strip()
    if not _TRAIN_ID_RE.match(value):
        raise cv.Invalid(
            "train_id must be 3 hex bytes (e.g. 'BF:7D:35' or 'BF7D35')"
        )
    hex_only = re.sub(r"[^0-9A-Fa-f]", "", value).upper()
    return f"{hex_only[0:2]}:{hex_only[2:4]}:{hex_only[4:6]}"


CONFIG_SCHEMA = cv.Schema(
    {
        cv.GenerateID(): cv.declare_id(KC450TrainComponent),
        cv.Optional(CONF_TRAIN_ID, default="BF:7D:35"): validate_train_id,
        cv.Optional(CONF_RAMP_TIME, default="1500ms"): cv.positive_time_period_milliseconds,
        cv.Optional(CONF_DEADBAND_TIME, default="250ms"): cv.positive_time_period_milliseconds,
        cv.Optional(CONF_IDLE_TIMEOUT, default="60s"): cv.positive_time_period_milliseconds,
        cv.Optional(CONF_ORDERED_THROTTLE, default=True): cv.boolean,
    }
).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)

    parts = [int(p, 16) for p in config[CONF_TRAIN_ID].split(":")]
    cg.add(var.set_default_train_id(parts[0], parts[1], parts[2]))

    ramp_ms = int(config[CONF_RAMP_TIME].total_milliseconds)
    cg.add(var.set_ramp_time_ms(ramp_ms))

    deadband_ms = int(config[CONF_DEADBAND_TIME].total_milliseconds)
    cg.add(var.set_deadband_ms(deadband_ms))

    idle_ms = int(config[CONF_IDLE_TIMEOUT].total_milliseconds)
    cg.add(var.set_idle_timeout_ms(idle_ms))
    ordered = config[CONF_ORDERED_THROTTLE]
    ORDERED_THROTTLE_BY_ID[str(config[CONF_ID])] = ordered
    cg.add(var.set_ordered_throttle(ordered))
