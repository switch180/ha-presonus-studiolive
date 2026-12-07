# Mixer card

The integration registers a **StudioLive Mixer** card automatically; no resource needs to be added. Add it from the dashboard card picker, or in YAML:

```yaml
type: custom:studiolive-mixer-card
title: Speakers
entities:
  - media_player.studiolive_24r_aux_5_6_monitors
  - media_player.studiolive_24r_aux_7_sub
```

Each strip has:

- the fader level in dB;
- a vertical fader, with unity (0 dB) marked;
- a mute button, which turns red when muted;
- the bus name;
- a "linked pair" label for stereo pairs.

While you drag a fader, the card sends up to 10 updates a second, then the final value when you let go.
