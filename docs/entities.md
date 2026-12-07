# Entities

Entity names come from the channel names on the console, for example "Aux 5 Monitors".

| Entity | Per | Notes |
|---|---|---|
| `media_player` | Main, each Aux, FX bus and Subgroup | Volume slider = fader position. Volume up/down steps in dB. Mute. A linked stereo pair is one entity ("Aux 5/6 Monitors"). Attributes: `volume_db`, `path`, `linked_with`. |
| `number` … volume | every channel and bus | Fader level in dB (−84 to +10). DCA faders are disabled by default. |
| `switch` … mute | every channel and bus | |
| `switch` … solo | channels and buses | Disabled by default |
| `number` … preamp gain | inputs | Analog preamp gain in dB. Disabled by default; unavailable when the input source is digital. |
| `number` / `switch` … send | input × aux | Only when the **Per-input send entities** option is on |
| `select` Project / Scene | console | Recalls a project, or a scene in the current project |
| `sensor` Loaded project / scene | console | |
| `binary_sensor` Connection | console | Diagnostic |

## Meters and the recorder

Live level meters update about 20 times a second, so they are never stored as entity states. The mixer card receives them directly over Home Assistant's websocket connection, and they don't enter your history database.

If you enable the optional meter sensors (disabled by default, updated at most once a second), keep them out of the recorder:

```yaml
recorder:
  exclude:
    entity_globs:
      - sensor.*_meter*
```

## Service: `presonus_studiolive.fade`

```yaml
action: presonus_studiolive.fade
target:
  entity_id: media_player.studiolive_24r_aux_7_sub
data:
  volume_db: -20
  duration: 3
```

## Volume vs gain

- **Volume** is the fader level.
- **Preamp gain** sets the input level going into the console.
- **Send level** is how much of an input goes into an aux mix.

Use volume for "turn the speakers up or down".
