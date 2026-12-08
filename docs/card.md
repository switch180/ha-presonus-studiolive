# Mixer card

The **StudioLive Mixer** card shows a vertical fader, a dB readout, live level meters and a mute button for each bus you add. It is bundled with the integration, because the live meters come from the integration's own websocket connection.

## How it's installed

Nothing to install by hand. The integration copies the card to `www/presonus_studiolive/` in your configuration folder and adds it to your dashboard resources (**Settings → Dashboards → ⋮ → Resources** lists `/local/presonus_studiolive/studiolive-mixer-card.js?v=<version>`). Home Assistant serves `/local` from the very start of boot, so the card loads like any other custom card, also on a dashboard that is open while Home Assistant restarts.

If your configuration had no `www` folder before, the first run uses `/presonus_studiolive/studiolive-mixer-card.js` and switches to `/local/…` after the next restart.

- After an upgrade the resource gets the new version number in its URL, so browsers and the companion apps load the new card instead of a cached copy.
- Deleting the integration removes the resource.
- A resource at `/presonus_studiolive/studiolive-mixer-card.js` or `/local/presonus_studiolive/studiolive-mixer-card.js` is managed by the integration: it is updated to the current version, and extra copies are removed. So is the file in `www/presonus_studiolive/`; other files you put there are left alone.
- If your dashboard resources are managed in YAML (`lovelace: resource_mode: yaml`), add it yourself (the integration still copies the file to `www/presonus_studiolive/`):

  ```yaml
  lovelace:
    resources:
      - url: /local/presonus_studiolive/studiolive-mixer-card.js?v=<version>
        type: module
  ```

  The type must be `module` (a `js` resource fails to load). Change the `?v=` number after each upgrade (or hard-refresh the browser and clear the app's cache) so the new card is loaded.

## Add it to a dashboard

Edit a dashboard → **Add card** → search for **StudioLive Mixer**. The picker shows a preview with your first bus media players. In the visual editor choose:

- **Title** (optional);
- **Bus media players**: the buses to show, in order (only this integration's media players are offered);
- **Live level meters**: on by default.

Names you set in YAML for individual strips are kept when you change the list in the editor.

## YAML

```yaml
type: custom:studiolive-mixer-card
title: Speakers
meters: true
entities:
  - media_player.studiolive_24r_aux_5_6_monitors
  - entity: media_player.studiolive_24r_aux_7_sub
    name: Subwoofer
```

| Option | Default | Description |
|---|---|---|
| `entities` | required | Bus media players of this integration. Each item is an entity ID, or `entity:` with an optional `name:` for the strip label. |
| `title` | none | Card title. |
| `meters` | `true` | Live level meters beside each fader. |

## What each strip shows

- the fader level in dB;
- a vertical fader with unity (0 dB) marked. It covers the console's full range up to +10 dB, whatever the **Max level at 100%** option is;
- live meters: a level bar and peak marker from −60 dB to full scale. Main shows left and right; a linked pair shows both sides;
- a mute button, red when muted;
- the strip name: the bus device's name (e.g. "Monitors"), or your `name:`;
- "linked pair" for stereo pairs.

While you drag a fader, the card sends up to 10 updates a second, then the final value when you let go.

## Meters

While the card is on screen, the meters update up to 20 times a second. They come straight from the integration over Home Assistant's websocket connection, so they create no entity states and no history. Faders and mutes work without them.

If the meters stay empty, check that the console can reach the Home Assistant host over UDP (the integration asks the console to send meters to it).
