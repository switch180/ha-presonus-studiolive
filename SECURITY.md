# Security policy

Report vulnerabilities privately through GitHub's **Report a vulnerability** button (Security tab), not in a public issue.

- The integration talks only to the console you configure. The console's protocol (UCNet) is unauthenticated and unencrypted on the LAN; keep the console on a trusted network segment.
- The console's state includes its access code. The integration never logs it, and diagnostics redact it along with the serial number and host.
- The bundled card writes Home Assistant values with `textContent` only and has no third-party dependencies.
- Releases are built by GitHub Actions from tags. Actions are pinned to commit SHAs and audited by zizmor.

## Review log
- 2026-12: initial security review. See the release notes for v0.1.0.
