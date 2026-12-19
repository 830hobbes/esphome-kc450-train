"""Base entity for KC450 BLE Train Controller."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from . import KC450ConfigEntry
from .const import DOMAIN


class KC450BaseEntity(Entity):
    """Base entity grouping train controls under a standalone HA device."""

    _attr_has_entity_name = True
    _attr_assumed_state = True

    def __init__(self, entry: KC450ConfigEntry) -> None:
        """Initialize the base entity."""
        self._entry = entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="LEGO / SuFunSu",
            model="Hogwarts Express 76423 (KC450RX-V11)",
        )
