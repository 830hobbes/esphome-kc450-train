"""The KC450 BLE Train Controller integration."""

import asyncio
from dataclasses import dataclass, field
import logging
import re
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import (
    ACTION_SET_SPEED,
    CONF_TRAIN_ID,
    CONF_TRANSMITTER_NODES,
    DEFAULT_TRAIN_ID,
    ESPHOME_DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.NUMBER, Platform.SELECT, Platform.BUTTON, Platform.SWITCH]

_TRAIN_ID_RE = re.compile(r"^[0-9A-Fa-f]{2}(?:[:-]?[0-9A-Fa-f]{2}){2}$")


@dataclass
class KC450RuntimeData:
    """Shared runtime state for a KC450 train config entry."""

    speed: int = 0
    reverse: bool = False
    polarity_inverted: bool = False
    command_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


type KC450ConfigEntry = ConfigEntry[KC450RuntimeData]


def normalize_train_id(raw: str) -> str | None:
    """Normalize a 3-byte hex train ID to XX:YY:ZZ, or return None if invalid."""
    cleaned = raw.strip()
    if not _TRAIN_ID_RE.match(cleaned):
        return None
    hex_only = re.sub(r"[^0-9A-Fa-f]", "", cleaned).upper()
    return f"{hex_only[0:2]}:{hex_only[2:4]}:{hex_only[4:6]}"


async def async_call_transmitter_action(
    hass: HomeAssistant,
    entry: KC450ConfigEntry,
    action_suffix: str,
    extra_data: dict[str, Any] | None = None,
) -> None:
    """Invoke a KC450 ESPHome API action across all configured transmitter nodes."""
    nodes: list[str] = list(entry.data.get(CONF_TRANSMITTER_NODES, []))
    if not nodes:
        raise HomeAssistantError("No ESPHome transmitter nodes are configured")

    train_id = entry.data.get(CONF_TRAIN_ID, DEFAULT_TRAIN_ID)
    payload: dict[str, Any] = {"train_id": train_id}
    if extra_data:
        payload.update(extra_data)

    available_services: list[str] = []
    missing_nodes: list[str] = []
    for node_slug in nodes:
        service_name = f"{node_slug}_{action_suffix}"
        if hass.services.has_service(ESPHOME_DOMAIN, service_name):
            available_services.append(service_name)
        else:
            missing_nodes.append(service_name)

    if not available_services:
        raise HomeAssistantError(
            f"None of the configured ESPHome nodes expose service '{ESPHOME_DOMAIN}.{nodes[0]}_{action_suffix}'. "
            "Install kc450_train_tx.yaml on the selected ESPHome node(s) or reconfigure the integration."
        )

    if missing_nodes:
        _LOGGER.debug(
            "Skipping ESPHome services not currently registered: %s",
            ", ".join(missing_nodes),
        )

    results = await asyncio.gather(
        *(
            hass.services.async_call(
                ESPHOME_DOMAIN,
                service_name,
                payload,
                blocking=True,
            )
            for service_name in available_services
        ),
        return_exceptions=True,
    )

    errors: list[str] = []
    successes = 0
    for service_name, result in zip(available_services, results, strict=True):
        if isinstance(result, BaseException):
            errors.append(f"{service_name}: {result}")
        else:
            successes += 1

    if errors and successes == 0:
        raise HomeAssistantError(
            f"Failed to send KC450 command via ESPHome: {'; '.join(errors)}"
        )
    if errors:
        _LOGGER.warning(
            "Some KC450 transmitter nodes failed (%s), but %d succeeded",
            "; ".join(errors),
            successes,
        )


async def async_set_motion(
    hass: HomeAssistant,
    entry: KC450ConfigEntry,
    *,
    speed: int | None = None,
    reverse: bool | None = None,
    inverted: bool | None = None,
) -> None:
    """Apply one user change to the latest target under the shared command lock."""
    runtime = entry.runtime_data
    async with runtime.command_lock:
        new_speed = runtime.speed if speed is None else speed
        new_reverse = runtime.reverse if reverse is None else reverse
        new_inverted = runtime.polarity_inverted if inverted is None else inverted
        # A direction change at rest must never start the transmitter.
        if speed is not None or new_speed:
            await async_call_transmitter_action(
                hass,
                entry,
                ACTION_SET_SPEED,
                {"speed": new_speed, "reverse": new_reverse != new_inverted},
            )
        runtime.speed = new_speed
        runtime.reverse = new_reverse
        runtime.polarity_inverted = new_inverted


async def async_setup_entry(hass: HomeAssistant, entry: KC450ConfigEntry) -> bool:
    """Set up KC450 BLE Train Controller from a config entry."""
    entry.runtime_data = KC450RuntimeData()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: KC450ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
