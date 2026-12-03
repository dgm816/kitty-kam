import json
import logging
import time
from collections.abc import Callable

import paho.mqtt.client as mqtt

from .config import Settings

log = logging.getLogger(__name__)


class MqttListener:
    """Subscribes to Frigate's event topic and hands each event to `on_event`."""

    def __init__(self, settings: Settings, on_event: Callable[[dict], None]):
        self._settings = settings
        self._on_event = on_event
        self._topic = f"{settings.mqtt_topic_prefix}/events"
        self.connected = False
        self.last_message_at: float | None = None

        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        if settings.mqtt_user:
            self._client.username_pw_set(settings.mqtt_user, settings.mqtt_password)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = lambda _c, _u, msg: self.handle_message(msg.topic, msg.payload)
        self._client.reconnect_delay_set(min_delay=1, max_delay=30)

    def start(self) -> None:
        # Async connect so a down broker never blocks startup; paho retries on its own.
        self._client.connect_async(self._settings.mqtt_host, self._settings.mqtt_port, keepalive=30)
        self._client.loop_start()

    def stop(self) -> None:
        self._client.loop_stop()
        self._client.disconnect()

    def handle_message(self, topic: str, payload: bytes) -> None:
        if topic != self._topic:
            return
        try:
            after = json.loads(payload).get("after")
        except (ValueError, AttributeError):
            log.warning("ignoring malformed event payload on %s", topic)
            return
        self.last_message_at = time.time()
        if after:
            try:
                self._on_event(after)
            except Exception:
                log.exception("failed to handle event")

    def _on_connect(self, client, _userdata, _flags, reason_code, _props=None) -> None:
        if reason_code == 0:
            self.connected = True
            client.subscribe(self._topic)  # re-subscribe on every (re)connect
            log.info("MQTT connected, subscribed to %s", self._topic)
        else:
            log.error("MQTT connect failed: %s", reason_code)

    def _on_disconnect(self, _client, _userdata, _flags, reason_code, _props=None) -> None:
        self.connected = False
        log.warning("MQTT disconnected: %s", reason_code)
