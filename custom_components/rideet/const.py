"""Constants for the unofficial Rideet integration."""

DOMAIN = "rideet"
VERSION = "0.3.0b3"
PUBLIC_CONFIG = "https://rideetapp.firebaseapp.com/__/firebase/init.json"
REST_BASE = "https://rideet-rest-api-hvphf6dcvq-ey.a.run.app/v1"
FUNCTION_BASE = "https://europe-west3-rideetapp.cloudfunctions.net"
CONF_AUTH = "auth"
CONF_POLL_INTERVAL = "poll_interval"
DEFAULT_POLL_INTERVAL = 300
MIN_POLL_INTERVAL = 60
MAX_POLL_INTERVAL = 3600
CONF_HISTORY_DAYS = "history_days"
DEFAULT_HISTORY_DAYS = 30
MAX_HISTORY_POINTS = 50000
PANEL_URL = "rideet"
STATIC_URL = "/rideet-static"

CONF_BATTERY_RED_BELOW = "battery_red_below"
CONF_BATTERY_GREEN_FROM = "battery_green_from"
DEFAULT_BATTERY_RED_BELOW = 12.0
DEFAULT_BATTERY_GREEN_FROM = 12.6
