"""Exercise the real HA service registry with local stand-ins for ESPHome nodes."""

from tempfile import TemporaryDirectory
from types import MappingProxyType
import unittest
from unittest.mock import Mock

from homeassistant.components.number import NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from custom_components.kc450_train import (
    KC450RuntimeData,
    button,
    config_flow,
    number,
    select,
    switch,
)


class TrainIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hass = HomeAssistant(tmp.name)
        self.entry = ConfigEntry(
            domain="kc450_train",
            title="Test train",
            data={"train_id": "AA:BB:CC", "transmitter_nodes": ["proxy_one"]},
            source="user",
            options={},
            version=1,
            minor_version=1,
            unique_id=None,
            subentries_data=None,
            discovery_keys=MappingProxyType({}),
        )
        self.entry.runtime_data = KC450RuntimeData()
        self.calls = []

        @callback
        def record(call):
            self.calls.append((call.service, dict(call.data)))

        self.record = record
        for action in ("set_speed", "set_throttle", "connect", "emergency_stop"):
            self.hass.services.async_register("esphome", "proxy_one_kc450_" + action, record)

        entities = []
        for platform in (number, select, switch, button):
            await platform.async_setup_entry(self.hass, self.entry, entities.extend)
        self.assertEqual(len(entities), 6)
        self.speed, self.direction, self.polarity, self.connect, self.stop, self.estop = entities
        for entity in entities:
            entity.hass = self.hass
            entity.async_write_ha_state = Mock()
        await self.speed.async_added_to_hass()

    async def test_direction_and_polarity(self):
        self.assertEqual((self.speed.native_min_value, self.speed.native_max_value), (0, 14))
        self.assertEqual(self.speed.native_step, 1)
        self.assertEqual(self.speed.mode, NumberMode.BOX)
        self.assertEqual(self.direction.current_option, "forward")
        await self.direction.async_select_option("reverse")
        self.assertFalse(self.calls)
        for speed in (1, 2, 7, 8, 13, 14):
            await self.speed.async_set_native_value(speed)
            self.assertEqual(
                self.calls[-1],
                ("proxy_one_kc450_set_speed", {"train_id": "AA:BB:CC", "speed": speed, "reverse": True}),
            )
        await self.speed.async_set_native_value(99)
        self.assertEqual(self.calls[-1][1]["speed"], 14)
        await self.polarity.async_turn_on()
        self.assertEqual(self.direction.current_option, "reverse")
        self.assertFalse(self.calls[-1][1]["reverse"])
        await self.direction.async_select_option("forward")
        self.assertTrue(self.calls[-1][1]["reverse"])
        self.assertEqual(self.calls[-1][1]["speed"], 14)

    async def test_buttons_reset_speed_without_retransmitting(self):
        await self.direction.async_select_option("reverse")
        for control, action in (
            (self.connect, "connect"),
            (self.stop, "set_throttle"),
            (self.estop, "emergency_stop"),
        ):
            await self.speed.async_set_native_value(9)
            count = len(self.calls)
            await control.async_press()
            await self.hass.async_block_till_done()
            self.assertEqual(len(self.calls), count + 1)
            self.assertEqual(self.calls[-1][0], "proxy_one_kc450_" + action)
            if control is self.stop:
                self.assertEqual(self.calls[-1][1]["throttle"], 0)
            self.assertEqual(self.speed.native_value, 0)
            self.assertEqual(self.entry.runtime_data.speed, 0)
            self.assertEqual(self.direction.current_option, "reverse")

    async def test_missing_service_preserves_previous_state(self):
        await self.speed.async_set_native_value(8)
        self.hass.services.async_remove("esphome", "proxy_one_kc450_set_speed")
        with self.assertRaises(HomeAssistantError):
            await self.speed.async_set_native_value(12)
        self.assertEqual(self.speed.native_value, 8)
        self.assertEqual(self.entry.runtime_data.speed, 8)
        with self.assertRaises(HomeAssistantError):
            await self.direction.async_select_option("reverse")
        self.assertEqual(self.direction.current_option, "forward")

    async def test_multiple_transmitters(self):
        self.entry.data["transmitter_nodes"].extend(["proxy_two", "offline"])
        self.hass.services.async_register("esphome", "proxy_two_kc450_set_speed", self.record)
        await self.speed.async_set_native_value(14)
        self.assertCountEqual(
            [name for name, _ in self.calls],
            ["proxy_one_kc450_set_speed", "proxy_two_kc450_set_speed"],
        )
        self.assertEqual(self.calls[0][1], self.calls[1][1])

    async def test_discovery_requires_new_speed_action(self):
        self.hass.config_entries = Mock()
        self.hass.config_entries.async_entries.return_value = []
        self.hass.services.async_register("esphome", "old_kc450_set_throttle", Mock())
        options, defaults = config_flow._discover_esphome_nodes(self.hass)
        self.assertEqual(defaults, ["proxy_one"])
        self.assertEqual(options[0]["value"], "proxy_one")
        schema = config_flow._build_schema(options, default_nodes=defaults)
        self.assertEqual(schema({})["transmitter_nodes"], ["proxy_one"])
