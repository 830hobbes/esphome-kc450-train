"""Constants for the KC450 BLE Train Controller integration."""

DOMAIN = "kc450_train"
ESPHOME_DOMAIN = "esphome"

DEFAULT_NAME = "Hogwarts Express"
DEFAULT_TRAIN_ID = "BF:7D:35"

CONF_NAME = "name"
CONF_TRANSMITTER_NODES = "transmitter_nodes"
CONF_TRAIN_ID = "train_id"

MAX_SPEED = 100
FORWARD = "forward"
REVERSE = "reverse"

ACTION_SET_SPEED = "kc450_set_speed"
ACTION_SET_THROTTLE = "kc450_set_throttle"
ACTION_EMERGENCY_STOP = "kc450_emergency_stop"
ACTION_CONNECT = "kc450_connect"
ACTION_STOP_BROADCAST = "kc450_stop_broadcast"


def signal_speed_reset(entry_id: str) -> str:
    """Return the dispatcher signal used to reset the speed entity."""
    return f"{DOMAIN}_{entry_id}_speed_sync"
