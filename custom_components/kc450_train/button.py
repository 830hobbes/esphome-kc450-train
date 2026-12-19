"""Button platform for KC450 BLE Train Controller."""

from dataclasses import dataclass
from typing import override

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import KC450ConfigEntry, async_call_transmitter_action
from .const import (
    ACTION_CONNECT,
    ACTION_EMERGENCY_STOP,
    ACTION_SET_THROTTLE,
    signal_speed_reset,
)
from .entity import KC450BaseEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True)
class _ButtonDef:
    key: str
    icon: str
    action_suffix: str
    extra_data: dict[str, int] | None = None


_BUTTON_DEFS: tuple[_ButtonDef, ...] = (
    _ButtonDef(
        key="connect",
        icon="mdi:bluetooth-connect",
        action_suffix=ACTION_CONNECT,
    ),
    _ButtonDef(
        key="stop",
        icon="mdi:stop",
        action_suffix=ACTION_SET_THROTTLE,
        extra_data={"throttle": 0},
    ),
    _ButtonDef(
        key="emergency_stop",
        icon="mdi:alert-octagon",
        action_suffix=ACTION_EMERGENCY_STOP,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KC450ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up button entities for the train device."""
    async_add_entities(KC450ButtonEntity(entry, definition) for definition in _BUTTON_DEFS)


class KC450ButtonEntity(KC450BaseEntity, ButtonEntity):
    """Represents a KC450 train control button."""

    def __init__(self, entry: KC450ConfigEntry, definition: _ButtonDef) -> None:
        """Initialize the button entity."""
        super().__init__(entry)
        self._def = definition
        self._attr_unique_id = f"{entry.entry_id}_{definition.key}"
        self._attr_translation_key = definition.key
        self._attr_icon = definition.icon

    @override
    async def async_press(self) -> None:
        """Send the button's command and reset tracked speed to 0."""
        runtime = self._entry.runtime_data
        async with runtime.command_lock:
            await async_call_transmitter_action(
                self.hass,
                self._entry,
                self._def.action_suffix,
                self._def.extra_data,
            )
            runtime.speed = 0
            async_dispatcher_send(
                self.hass, signal_speed_reset(self._entry.entry_id), 0
            )
