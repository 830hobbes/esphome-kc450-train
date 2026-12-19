import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import select
from esphome.const import CONF_ID

from . import CONF_KC450_TRAIN_ID, KC450TrainComponent, kc450_train_ns

DEPENDENCIES = ["kc450_train"]

KC450DirectionSelect = kc450_train_ns.class_(
    "KC450DirectionSelect", select.Select, cg.Component
)

CONFIG_SCHEMA = select.select_schema(
    KC450DirectionSelect, icon="mdi:arrow-left-right"
).extend(
    {cv.GenerateID(CONF_KC450_TRAIN_ID): cv.use_id(KC450TrainComponent)}
).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    parent = await cg.get_variable(config[CONF_KC450_TRAIN_ID])
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    await select.register_select(var, config, options=["Forward", "Reverse"])
    cg.add(var.set_parent(parent))
