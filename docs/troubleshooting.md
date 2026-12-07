# Troubleshooting

- **Cannot connect:** check that the console is reachable on TCP 53000 from the Home Assistant host. Universal Control and UC Surface can stay connected at the same time.
- **The console isn't discovered:** discovery listens for the console's broadcasts on UDP 47809, so Home Assistant must be on the same network segment (host networking; Home Assistant OS does this). Add it by IP address instead.
- **Entities go unavailable:** the integration reconnects by itself, with a backoff of 2 s rising to 30 s. The **Connection** sensor shows the link state and since when; **Offline since** shows when it dropped. The log gets one warning when the link drops and one line when it's back, with how long it was down. Diagnostics list the recent outages. With the **Report a long outage in Repairs** option, an outage over 15 minutes shows under Settings → Repairs.
- **Connected but nothing updates, or it never finishes connecting:** if the console accepts the connection but sends no state, its control service has hung. Switch the console off and on.
- **The card's meters stay empty:** the console sends meters to the Home Assistant host over UDP. A firewall or a container network that blocks incoming UDP from the console stops them; faders and mutes still work.
- **Preamp gain is unavailable:** that input's source is digital (network or USB), so the analog preamp isn't used.
- **Diagnostics:** Settings → Devices & services → PreSonus StudioLive → ⋮ → Download diagnostics. The access code, serial and host are redacted.
- **Debug logging:**

  ```yaml
  logger:
    logs:
      custom_components.presonus_studiolive: debug
      aiostudiolive: debug
  ```
