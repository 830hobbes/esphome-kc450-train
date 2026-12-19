import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import button
from esphome.const import CONF_ID

from . import CONF_KC450_TRAIN_ID, KC450TrainComponent, kc450_train_ns

DEPENDENCIES = ["kc450_train"]

CONF_ACTION = "action"

KC450ActionButton = kc450_train_ns.class_(
    "KC450ActionButton", button.Button, cg.Component
)
KC450ButtonAction = kc450_train_ns.enum("KC450ButtonAction")

ACTIONS = {
    "connect": KC450ButtonAction.KC450_BUTTON_CONNECT,
    "stop": KC450ButtonAction.KC450_BUTTON_STOP,
    "emergency_stop": KC450ButtonAction.KC450_BUTTON_EMERGENCY_STOP,
    "stop_broadcast": KC450ButtonAction.KC450_BUTTON_STOP_BROADCAST,
}

CONFIG_SCHEMA = button.button_schema(KC450ActionButton).extend(
    {
        cv.GenerateID(CONF_KC450_TRAIN_ID): cv.use_id(KC450TrainComponent),
        cv.Required(CONF_ACTION): cv.enum(ACTIONS, lower=True),
    }
).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    parent = await cg.get_variable(config[CONF_KC450_TRAIN_ID])
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    await button.register_button(var, config)
    cg.add(var.set_parent(parent))
    cg.add(var.set_action(ACTIONS[config[CONF_ACTION]]))
