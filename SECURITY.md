# Security Policy & Zero-Egress Guarantee

## Zero-Egress Guarantee

`agent-replay` is engineered for **100% offline, zero-egress execution**:

- **No Telemetry or Network Calls:** `agent-replay` itself makes zero outbound network requests. During `playback` and `diff`, all agent trajectories execute completely offline from local `.cassette.sqlite` files.
- **User-Controlled Cassette Storage:** Cassettes are standard SQLite files stored locally where you configure (`cassette=...`).
- **Sensitive Data Guidance:** When recording trajectories against live APIs that handle customer PII or bearer tokens, strip or sanitize secrets before committing `.cassette.sqlite` files to shared Git repositories (or pair with `pii-airlock`).

## Threat Model

| Threat Vector | Mitigation |
| :--- | :--- |
| Accidental live API calls during CI replay | `replay.playback(..., strict=True)` intercepts `replay.step` / `wrap_client` calls offline and raises `ReplayMismatchError` on any unrecorded or drifted step. |
| SQL injection in cassette queries | All SQLite operations use parameterized queries (`?` placeholders) and strict schema definitions. |
| Silent regression in prompt/tool schemas | Deterministic SHA-256 canonical JSON hashing (`input_hash`, `output_hash`) catches subtle schema or payload drift. |

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `0.1.x` | Yes |

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.
Email security reports privately to **32707843+yoursamitgupta@users.noreply.github.com** with reproduction details and `agent-replay --version`. We acknowledge reports within 48 hours.
