# Security Policy

## Supported versions

Only the latest release gets security fixes.

| Version | Supported |
| ------- | --------- |
| 0.1.x   | ✅        |
| older   | ❌        |

## Scope

Isolation with `bubblewrap` is not a security guarantee: an app can reach the Wayland and
audio sockets (microphone included), the GPU and, if allowed, the network. The signature
check shows that a file was not changed, not who signed it. See "Limits" in the README.

## Reporting a vulnerability

Please report it privately through GitHub's
[private vulnerability reporting](https://github.com/MmuradC/atl-launcher/security/advisories/new)
(the **Security** tab → **Report a vulnerability**), not in a public issue.

Include what you found, how to reproduce it, and which version and system you used.
