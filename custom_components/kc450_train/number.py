"""Number platform for KC450 BLE Train Controller."""

from typing import override

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import KC450ConfigEntry, async_set_motion
from .const import MAX_SPEED, signal_speed_reset
from .entity import KC450BaseEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KC450ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the train speed number entity."""
    async_add_entities([KC450SpeedNumberEntity(entry)])


class KC450SpeedNumberEntity(KC450BaseEntity, NumberEntity):
    """Requested speed. The receiver has no feedback channel."""

    _attr_translation_key = "speed"
    _attr_icon = "mdi:train"
    _attr_native_min_value = 0.0
    _attr_native_max_value = float(MAX_SPEED)
    _attr_native_step = 1.0
    _attr_mode = NumberMode.SLIDER

    def __init__(self, entry: KC450ConfigEntry) -> None:
        """Initialize the speed entity."""
        super().__init__(entry)
        self._attr_unique_id = f"{entry.entry_id}_speed"
        self._attr_native_value = 0.0

    @override
    async def async_added_to_hass(self) -> None:
        """Subscribe to speed reset/sync signals from button entities."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_speed_reset(self._entry.entry_id),
                self._handle_speed_sync,
            )
        )

    @callback
    def _handle_speed_sync(self, new_speed: int) -> None:
        """Update displayed slider value without re-transmitting."""
        self._attr_native_value = float(new_speed)
        self.async_write_ha_state()

    @override
    async def async_set_native_value(self, value: float) -> None:
        """Send target speed to the ESPHome proxy node(s)."""
        speed = max(0, min(MAX_SPEED, round(value)))
        await async_set_motion(self.hass, self._entry, speed=speed)
        self._attr_native_value = float(speed)
        self.async_write_ha_state()
