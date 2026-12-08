# Mixer card

The integration adds the **StudioLive Mixer** card to your dashboard resources automatically (**Settings → Dashboards → ⋮ → Resources** shows `/presonus_studiolive/studiolive-mixer-card.js`), so it loads like any other custom card, also when a dashboard is open while Home Assistant restarts. The resource is updated on upgrades and removed when you delete the integration. If your dashboard resources are managed in YAML, add it there as a `module`. Add it from the dashboard card picker, or in YAML:

```yaml
type: custom:studiolive-mixer-card
title: Speakers
meters: true   # live level meters (the default); false turns them off
entities:
  - media_player.studiolive_24r_aux_5_6_monitors
  - media_player.studiolive_24r_aux_7_sub
```

Each strip has:

- the fader level in dB;
- a vertical fader, with unity (0 dB) marked;
- live level meters beside the fader: a level bar and a peak marker, from −60 dB to full scale. Main shows left and right; a linked pair shows both sides;
- a mute button, which turns red when muted;
- the bus name (its device name, e.g. "Monitors"; set `name:` per entity to override);
- a "linked pair" label for stereo pairs.

The card's faders cover the console's full range, up to +10 dB, whatever the **Max level at 100%** option is. While you drag a fader, the card sends up to 10 updates a second, then the final value when you let go.

## Meters

While the card is on screen, the meters update up to 20 times a second. They come straight from the integration over Home Assistant's websocket connection, so they create no entity states and no history. Faders and mutes work without them.

If the meters stay empty, check that the console can reach the Home Assistant host over UDP (the integration asks the console to send meters to it).
