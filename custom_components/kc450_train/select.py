"""Direction selector for the KC450 train."""

from typing import override

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import KC450ConfigEntry, async_set_motion
from .const import FORWARD, REVERSE
from .entity import KC450BaseEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KC450ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the direction selector."""
    async_add_entities([KC450DirectionSelect(entry)])


class KC450DirectionSelect(KC450BaseEntity, SelectEntity):
    """Logical travel direction, independent of motor wiring."""

    _attr_translation_key = "direction"
    _attr_icon = "mdi:arrow-left-right"
    _attr_options = [FORWARD, REVERSE]
    _attr_current_option = FORWARD

    def __init__(self, entry: KC450ConfigEntry) -> None:
        """Initialize the direction selector."""
        super().__init__(entry)
        self._attr_unique_id = f"{entry.entry_id}_direction"

    @override
    async def async_select_option(self, option: str) -> None:
        """Keep the speed target and let the transmitter handle reversal."""
        if option not in self._attr_options:
            raise ValueError(f"Invalid direction: {option}")
        await async_set_motion(self.hass, self._entry, reverse=option == REVERSE)
        self._attr_current_option = option
        self.async_write_ha_state()
