# Test fixtures

## `frigate_mqtt_events.jsonl`

Real `frigate/events` MQTT messages, one JSON object per line, **exactly as the broker delivered
them**. Captured from Frigate 0.18.3 on 2026-12-03 while two test cameras watched a living room
(a classification model named the dogs, standing in for the cats).

It is a hand-picked slice of a 150-second capture: 8 whole events, 22 messages, in the order they
arrived. Messages were chosen, not edited.

| Event | What it covers |
|---|---|
| `..mhlqeb` | a named dog on the *outside* camera, mid-event until its `end` |
| `..h1jkh2` | a named dog on the *inside* camera, through to its `end` |
| `..0g2yoy` | a dog that stays unnamed until its very last (`end`) message |
| `..tqevhr` | a different dog ("Ollie"), stationary, still being tracked when the capture stopped |
| `..e84fb3` | an event whose only message here is its `end` (it began before we listened) |
| `..9bho8i` | a dog that was never named |
| `..ltt4f6` | a misdetection labelled `cat`, never named |
| `..3a0p78` | a person (must be ignored) |

Things the real data shows that are easy to get wrong:

- `sub_label` is `null` or a `[name, score]` list, never a bare string.
- A name can arrive late, even in the `end` message.
- In `end` messages `after.active` is still `true`; the event is over when `end_time` is set.
- A resting object reports `active: false` and `stationary: true` while still being tracked.

Camera names are the test cameras' (`test_-_reolink_rlc-811a`, `test_cam_-_ankke_i91by`); the tests
map them to "outside" and "inside". The older `frigate_api_events.json` is the REST (`/api/events`)
shape of the same kind of event.
