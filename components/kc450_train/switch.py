import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import switch
from esphome.const import CONF_ID, ENTITY_CATEGORY_CONFIG

from . import CONF_KC450_TRAIN_ID, KC450TrainComponent, kc450_train_ns

DEPENDENCIES = ["kc450_train"]

KC450PolaritySwitch = kc450_train_ns.class_(
    "KC450PolaritySwitch", switch.Switch, cg.Component
)

CONFIG_SCHEMA = switch.switch_schema(
    KC450PolaritySwitch,
    icon="mdi:swap-horizontal",
    entity_category=ENTITY_CATEGORY_CONFIG,
).extend(
    {
        cv.GenerateID(CONF_KC450_TRAIN_ID): cv.use_id(KC450TrainComponent),
    }
).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    parent = await cg.get_variable(config[CONF_KC450_TRAIN_ID])
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    await switch.register_switch(var, config)
    cg.add(var.set_parent(parent))
