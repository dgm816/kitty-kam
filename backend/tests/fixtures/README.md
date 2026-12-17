# Test fixtures

## `frigate_mqtt_events.jsonl`

Real `frigate/events` MQTT messages, one JSON object per line, as the broker delivered them.
Captured from Frigate 0.18.3 on 2026-12-03 while two test cameras watched a living room, before
the cats were on camera: dogs stood in for them, named by a classification model.

It is a hand-picked slice of a 150-second capture: 8 whole events, 22 messages, in the order they
arrived. Messages were chosen, not edited, with one exception: the stand-ins were renamed after
the fact. The named dog is now `Pete` and labelled `cat`, the second named dog is `Mittens` (a cat
that isn't ours) and labelled `cat`, and the dog that was never named is still a `dog`. Only those
`label` and `sub_label` values changed; everything else (structure, timing, scores) is as captured.

| Event | What it covers |
|---|---|
| `..mhlqeb` | Pete on the *outside* camera, mid-event until its `end` |
| `..h1jkh2` | Pete on the *inside* camera, through to its `end` |
| `..0g2yoy` | a cat that stays unnamed until its very last (`end`) message names it Pete |
| `..tqevhr` | a cat that isn't ours ("Mittens"), stationary, still being tracked when the capture stopped |
| `..e84fb3` | Mittens again: an event whose only message here is its `end` (it began before we listened) |
| `..9bho8i` | a dog (ignored: only `cat` is tracked) |
| `..ltt4f6` | a misdetection labelled `cat`, never named |
| `..3a0p78` | a person (must be ignored) |

Things the real data shows that are easy to get wrong:

- `sub_label` is `null` or a `[name, score]` list, never a bare string.
- A name can arrive late, even in the `end` message.
- In `end` messages `after.active` is still `true`; the event is over when `end_time` is set.
- A resting object reports `active: false` and `stationary: true` while still being tracked.

Camera names are the test cameras' (`test_-_reolink_rlc-811a`, `test_cam_-_ankke_i91by`); the tests
map them to "outside" and "inside". The older `frigate_api_events.json` is the REST (`/api/events`)
shape of the same kind of event, with the same renaming (its named event is `Pete`).
