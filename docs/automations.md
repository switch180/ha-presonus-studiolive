# Automations and cards

## Blueprints

| Blueprint | What it does | |
|---|---|---|
| Quiet hours fade | Fades buses to a quiet level at night and back in the morning | [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fswitch180%2Fha-presonus-studiolive%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpresonus_studiolive%2Fquiet_hours_fade.yaml) |
| Mute a bus after silence | Mutes a bus, or switches off an amp plug, when its **Signal** sensor has been off for a while (needs **Signal and clip sensors**) | [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fswitch180%2Fha-presonus-studiolive%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpresonus_studiolive%2Fmute_after_silence.yaml) |
| Mute when everyone leaves | Turns buses off when the home zone is empty, optionally back on when someone arrives | [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fswitch180%2Fha-presonus-studiolive%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpresonus_studiolive%2Fmute_when_away.yaml) |

## Recipes

### Duck the speakers and restore them

`scene.create` snapshots the bus media players (volume and mute); `scene.turn_on` puts them back.

```yaml
actions:
  - action: scene.create
    data:
      scene_id: before_doorbell
      snapshot_entities:
        - media_player.studiolive_24r_aux_5_6_monitors
  - action: presonus_studiolive.fade
    target:
      entity_id: media_player.studiolive_24r_aux_5_6_monitors
    data:
      volume_db: -30
      duration: 1
      wait: true
  - delay: 20
  - action: scene.turn_on
    target:
      entity_id: scene.before_doorbell
```

### Turn the amplifier on with the speakers

```yaml
triggers:
  - trigger: state
    entity_id: media_player.studiolive_24r_aux_5_6_monitors
    from: "off"
actions:
  - action: switch.turn_on
    target:
      entity_id: switch.amp_plug
```

### A tile card with volume buttons

```yaml
type: tile
entity: media_player.studiolive_24r_aux_5_6_monitors
features:
  - type: media-player-volume-slider
  - type: media-player-volume-buttons
```

Tapping the tile icon turns the bus on or off (= unmute / mute). The slider's 100% is **Max level at 100%**.

### A one-tap mute button (Mushroom)

```yaml
type: custom:mushroom-template-card
entity: media_player.studiolive_24r_aux_5_6_monitors
primary: Monitors
secondary: "{{ 'Muted' if is_state(entity, 'off') else state_attr(entity, 'volume_db') ~ ' dB' }}"
icon: "{{ 'mdi:speaker-off' if is_state(entity, 'off') else 'mdi:speaker' }}"
color: "{{ 'red' if is_state(entity, 'off') else 'green' }}"
tap_action:
  action: toggle
```

### Music Assistant

Use the bus **media player** as the volume and mute control of a Music Assistant player (player settings → *Volume control* / *Mute control*). Don't use the dB `number` entities for that: Music Assistant sends 0–100 %, which only the media player maps to the fader (up to **Max level at 100%**).
