# Troubleshooting

- **Cannot connect:** check that the console is reachable on TCP 53000 from the Home Assistant host. Universal Control and UC Surface can stay connected at the same time.
- **Entities go unavailable:** the integration reconnects by itself, with a backoff of 2 s rising to 30 s. The **Connection** sensor shows the link state.
- **Preamp gain is unavailable:** that input's source is digital (network or USB), so the analog preamp isn't used.
- **Diagnostics:** Settings → Devices & services → PreSonus StudioLive → ⋮ → Download diagnostics. The access code, serial and host are redacted.
- **Debug logging:**

  ```yaml
  logger:
    logs:
      custom_components.presonus_studiolive: debug
      aiostudiolive: debug
  ```
