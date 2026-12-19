"""Config flow for KC450 BLE Train Controller."""

from typing import Any, override

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from homeassistant.util import slugify

from . import normalize_train_id
from .const import (
    ACTION_SET_SPEED,
    CONF_NAME,
    CONF_TRAIN_ID,
    CONF_TRANSMITTER_NODES,
    DEFAULT_NAME,
    DEFAULT_TRAIN_ID,
    DOMAIN,
    ESPHOME_DOMAIN,
)


def _discover_esphome_nodes(hass) -> tuple[list[SelectOptionDict], list[str]]:
    """Return selectable ESPHome nodes and preferred defaults."""
    esphome_services = hass.services.async_services().get(ESPHOME_DOMAIN, {})
    ready_slugs = {
        service_name[: -(len(ACTION_SET_SPEED) + 1)]
        for service_name in esphome_services
        if service_name.endswith(f"_{ACTION_SET_SPEED}")
    }

    nodes_by_slug: dict[str, tuple[str, bool]] = {}
    for entry in hass.config_entries.async_entries(ESPHOME_DOMAIN):
        raw_name = entry.data.get("device_name") or entry.title
        node_slug = slugify(raw_name)
        if not node_slug:
            continue
        is_ready = node_slug in ready_slugs
        label = f"{entry.title} — Ready" if is_ready else entry.title
        nodes_by_slug[node_slug] = (label, is_ready)

    for node_slug in ready_slugs:
        if node_slug not in nodes_by_slug:
            nodes_by_slug[node_slug] = (f"{node_slug} — Ready", True)

    sorted_items = sorted(
        nodes_by_slug.items(),
        key=lambda item: (
            not item[1][1],
            item[1][0].lower(),
        ),
    )

    options = [
        SelectOptionDict(value=slug, label=label)
        for slug, (label, _) in sorted_items
    ]

    preferred_defaults = [slug for slug, (_, ready) in sorted_items if ready]
    return options, preferred_defaults


def _build_schema(
    options: list[SelectOptionDict],
    default_nodes: list[str] | None = None,
    include_defaults: bool = True,
) -> vol.Schema:
    """Build user or reconfigure form schema."""
    name_key = (
        vol.Required(CONF_NAME, default=DEFAULT_NAME)
        if include_defaults
        else vol.Required(CONF_NAME)
    )
    nodes_key = (
        vol.Required(CONF_TRANSMITTER_NODES, default=default_nodes or [])
        if include_defaults and default_nodes
        else vol.Required(CONF_TRANSMITTER_NODES)
    )
    train_id_key = (
        vol.Required(CONF_TRAIN_ID, default=DEFAULT_TRAIN_ID)
        if include_defaults
        else vol.Required(CONF_TRAIN_ID)
    )
    return vol.Schema(
        {
            name_key: str,
            nodes_key: SelectSelector(
                SelectSelectorConfig(
                    options=options,
                    multiple=True,
                    mode=SelectSelectorMode.LIST,
                )
            ),
            train_id_key: str,
        }
    )


class KC450TrainConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle config flow for KC450 BLE Train Controller."""

    VERSION = 1

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle initial setup step."""
        options, default_nodes = _discover_esphome_nodes(self.hass)
        if not options:
            return self.async_abort(reason="no_esphome_nodes")

        errors: dict[str, str] = {}
        if user_input is not None:
            nodes = user_input.get(CONF_TRANSMITTER_NODES) or []
            norm_id = normalize_train_id(user_input.get(CONF_TRAIN_ID, ""))
            if not nodes:
                errors[CONF_TRANSMITTER_NODES] = "missing_transmitter_node"
            if norm_id is None:
                errors[CONF_TRAIN_ID] = "invalid_train_id"
            if not errors and norm_id is not None:
                title = (user_input.get(CONF_NAME) or DEFAULT_NAME).strip() or DEFAULT_NAME
                cleaned = {
                    CONF_NAME: title,
                    CONF_TRANSMITTER_NODES: list(nodes),
                    CONF_TRAIN_ID: norm_id,
                }
                return self.async_create_entry(title=title, data=cleaned)

        return self.async_show_form(
            step_id="user",
            data_schema=_build_schema(options, default_nodes=default_nodes),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfigure flow so transmitter nodes can be changed anytime."""
        entry = self._get_reconfigure_entry()
        options, _ = _discover_esphome_nodes(self.hass)
        if not options:
            return self.async_abort(reason="no_esphome_nodes")

        errors: dict[str, str] = {}
        if user_input is not None:
            nodes = user_input.get(CONF_TRANSMITTER_NODES) or []
            norm_id = normalize_train_id(user_input.get(CONF_TRAIN_ID, ""))
            if not nodes:
                errors[CONF_TRANSMITTER_NODES] = "missing_transmitter_node"
            if norm_id is None:
                errors[CONF_TRAIN_ID] = "invalid_train_id"
            if not errors and norm_id is not None:
                title = (user_input.get(CONF_NAME) or DEFAULT_NAME).strip() or DEFAULT_NAME
                cleaned = {
                    CONF_NAME: title,
                    CONF_TRANSMITTER_NODES: list(nodes),
                    CONF_TRAIN_ID: norm_id,
                }
                return self.async_update_reload_and_abort(
                    entry,
                    title=title,
                    data=cleaned,
                )

        suggested = {
            CONF_NAME: entry.title,
            CONF_TRANSMITTER_NODES: list(entry.data.get(CONF_TRANSMITTER_NODES, [])),
            CONF_TRAIN_ID: entry.data.get(CONF_TRAIN_ID, DEFAULT_TRAIN_ID),
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _build_schema(options, include_defaults=False),
                suggested,
            ),
            errors=errors,
        )
