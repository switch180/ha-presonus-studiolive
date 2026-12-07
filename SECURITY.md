# Security policy

Report vulnerabilities privately through GitHub's **Report a vulnerability** button (Security tab), not in a public issue.

- The integration talks only to the console you configure. The console's protocol (UCNet) is unauthenticated and unencrypted on the LAN; keep the console on a trusted network segment.
- The console's state includes its access code. The integration never logs it, and diagnostics redact it along with the serial number and host.
- The bundled card writes Home Assistant values with `textContent` only and has no third-party dependencies.
- Releases are built by GitHub Actions from tags. Actions are pinned to commit SHAs and audited by zizmor.

## Review log
- 2026-12-07: multi-agent security review with adversarial verification. Fixed in v0.1.0: client closed on failed setup (no reconnect leak), console channel counts clamped, type-checked console values with de-duplicated error logging, entry unique id is the console identity (a different console at the address is refused), same-repo-only Copilot handoff, cancellable fades, preamp range validation. The card was reviewed for XSS: all values use textContent.
