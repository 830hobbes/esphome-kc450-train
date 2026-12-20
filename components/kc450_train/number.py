import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import number
from esphome.const import CONF_ID, CONF_MODE

from . import (
    CONF_KC450_TRAIN_ID,
    KC450TrainComponent,
    ORDERED_THROTTLE_BY_ID,
    kc450_train_ns,
)

DEPENDENCIES = ["kc450_train"]

KC450SpeedNumber = kc450_train_ns.class_(
    "KC450SpeedNumber", number.Number, cg.Component
)

CONFIG_SCHEMA = number.number_schema(
    KC450SpeedNumber,
    icon="mdi:train",
).extend(
    {
        cv.GenerateID(CONF_KC450_TRAIN_ID): cv.use_id(KC450TrainComponent),
        cv.Optional(CONF_MODE, default="BOX"): cv.enum(number.NUMBER_MODES, upper=True),
    }
).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    parent = await cg.get_variable(config[CONF_KC450_TRAIN_ID])
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    ordered = ORDERED_THROTTLE_BY_ID.get(str(config[CONF_KC450_TRAIN_ID]), True)
    await number.register_number(
        var, config, min_value=0, max_value=14 if ordered else 100, step=1
    )
    cg.add(var.set_parent(parent))
