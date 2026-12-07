# Troubleshooting

- **Cannot connect:** check that the console is reachable on TCP 53000 from the Home Assistant host. Universal Control and UC Surface can stay connected at the same time.
- **The console isn't discovered:** discovery listens for the console's broadcasts on UDP 47809, so Home Assistant must be on the same network segment (host networking; Home Assistant OS does this). Add it by IP address instead.
- **Entities go unavailable:** the integration reconnects by itself, with a backoff of 2 s rising to 30 s. The **Connection** sensor shows the link state, and the log gets one line when the link drops and one when it's back.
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
