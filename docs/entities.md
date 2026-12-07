# Entities

Entity names come from the channel names on the console, for example "Aux 5 Monitors".

By default you get Main, the aux buses, the mute groups and the console-wide entities. Inputs, FX, subgroups, DCAs and sends are options (**Settings → Devices & services → PreSonus StudioLive → Configure**); see [Options](install.md#options).

| Entity | Per | Notes |
|---|---|---|
| `media_player` | Main, each Aux, FX bus and Subgroup | Volume 100% = the **Max level at 100%** option (0 dB, unity, by default), so voice commands, tiles and Music Assistant can't push the bus into overdrive. Volume up/down steps in dB and stops at that level. Mute. A linked stereo pair is one entity ("Aux 5/6 Monitors"). Attributes: `volume_db`, `max_db`, `fader_position` (raw fader 0–1 over the full −84…+10 dB range), `path`, `linked_with`. |
| `number` … volume | every channel and bus | Fader level in dB (−84 to +10). DCA faders are disabled by default. |
| `switch` … mute | every channel and bus | |
| `switch` … solo | inputs, returns, FX returns, aux buses, subgroups, DCAs | Disabled by default. Main and FX buses have no solo. |
| `binary_sensor` Solo active | console | On while anything on the console is soloed |
| `switch` mute groups 1–8 | console | Named as on the console ("Mute group 3" when unnamed). On = the group's mutes are engaged. |
| `number` … preamp gain | inputs | Analog preamp gain in dB. Disabled by default; unavailable when the input source is digital. |
| `number` / `switch` … send | input × aux | Only when the **Per-input send entities** option is on |
| `select` Project / Scene | console | Recalls a project, or a scene in the current project |
| `sensor` Loaded project / scene | console | |
| `binary_sensor` Connection | console | Diagnostic |
| `sensor` … meter | Main L and R, each aux bus, each input | Peak level of the last second in dB (0 = full scale). Diagnostic, disabled by default; see below. A channel the console doesn't meter stays unknown. |

## Meters and the recorder

Live level meters update about 20 times a second, so they are never stored as entity states. The mixer card receives them directly over Home Assistant's websocket connection, and they don't enter your history database.

The optional meter sensors:

- are disabled by default;
- update at most once a second, with the peak level of the last second;
- have no state class, so Home Assistant keeps no long-term statistics for them;
- record no attributes.

If you enable them, their states still go to the recorder unless you exclude them. Use your console's entity prefix (here `studiolive_24r`) so the glob doesn't catch other integrations' meter sensors:

```yaml
recorder:
  exclude:
    entity_globs:
      - sensor.studiolive_24r_*_meter*
      # optional: fader levels and bus volumes also change often while a fader moves
      - number.studiolive_24r_*
      - media_player.studiolive_24r_*
```

## Action: `presonus_studiolive.fade`

Fades a bus media player or any fader (`number` … volume) to a level in dB over a time:

```yaml
action: presonus_studiolive.fade
target:
  entity_id: media_player.studiolive_24r_aux_7_sub
data:
  volume_db: -20
  duration: 3
```

- On a media player the target is limited to **Max level at 100%**; on a `number` fader it isn't.
- The fade runs in the background, so the automation goes on at once. Add `wait: true` to wait for it to finish.
- Changing the same channel's volume (slider, up/down, the `number`), muting it, or starting another fade on it stops a running fade. On a linked pair, either side counts.

## Errors in automations

When an action can't reach the console, the automation trace and the phone toast say so, for example "The mixer is not connected." While the connection is down the entities are unavailable. The integration logs one line when the connection drops and one when it's back.

## Volume vs gain

- **Volume** is the fader level.
- **Preamp gain** sets the input level going into the console.
- **Send level** is how much of an input goes into an aux mix.

Use volume for "turn the speakers up or down".
