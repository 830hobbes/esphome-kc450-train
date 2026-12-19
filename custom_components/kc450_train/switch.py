"""Switch platform for KC450 BLE Train Controller."""

from typing import Any, override

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import KC450ConfigEntry, async_set_motion
from .entity import KC450BaseEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KC450ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the polarity invert switch entity."""
    async_add_entities([KC450PolarityInvertSwitchEntity(entry)])


class KC450PolarityInvertSwitchEntity(KC450BaseEntity, RestoreEntity, SwitchEntity):
    """Config switch to invert motor polarity."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "invert_polarity"
    _attr_icon = "mdi:swap-horizontal"

    def __init__(self, entry: KC450ConfigEntry) -> None:
        """Initialize the polarity switch."""
        super().__init__(entry)
        self._attr_unique_id = f"{entry.entry_id}_invert_polarity"
        self._attr_is_on = False

    @override
    async def async_added_to_hass(self) -> None:
        """Restore previous polarity inversion state."""
        last_state = await self.async_get_last_state()
        is_on = last_state is not None and last_state.state == STATE_ON
        self._attr_is_on = is_on
        self._entry.runtime_data.polarity_inverted = is_on

    async def _async_set_inverted(self, inverted: bool) -> None:
        await async_set_motion(self.hass, self._entry, inverted=inverted)
        self._attr_is_on = inverted
        self.async_write_ha_state()

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Invert forward/reverse polarity."""
        await self._async_set_inverted(True)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Restore normal forward/reverse polarity."""
        await self._async_set_inverted(False)
