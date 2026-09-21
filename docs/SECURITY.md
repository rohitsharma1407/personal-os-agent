# Security

The model receives only allowlisted tool schemas. The router validates names and arguments; it does not provide arbitrary shell or file deletion tools. Sensitive actions use interactive confirmation.

ADB trust is device-local authorization, not a general authentication protocol. No unauthenticated control server or remote access layer is implemented. Do not add one without authenticated pairing, encryption, expiry, audit logging, and explicit user approval.

Do not store API keys, passwords, private tokens, or unnecessary personal content in shared memory.

## Audit Log Redaction Policy

Tool calls are audit-logged to `logs/tool_audit.log`. The following rules apply:

| Parameter | Handling | Reason |
|-----------|----------|--------|
| `search_text` | **REDACTED** to `[REDACTED]` | May contain sensitive user input (messages, passwords, personal text) |
| All other tool arguments | Logged as JSON | Allowlisted tools have structured, bounded parameters |
| `app_name` (laptop) | Logged in full | Fixed allowlist values only (chrome, notepad, etc.) |
| `app_name` (phone) | Logged in full | Fixed allowlist values only (spotify, whatsapp, etc.) |
| Device IDs | Logged in full | Internal identifiers, not secrets |
| Error messages | Logged in full | May contain tool-level diagnostics, not secrets |

Redaction is applied in `agent/tool_router.py:_log()` (line 43-44). The audit log format is:

```
tool=<name> args=<json> success=<True|False> error=<message if failure>
```

Permission decisions are separately audit-logged to `logs/permissions.log` with the format:

```
action=<name> risk=<level> allowed=<True|False> cached=<True|False>
```

No permission keys (SHA-256 hashes) or raw parameters appear in the permissions log.

## Log File Permissions

On POSIX systems (Linux, macOS), log files and store files are set to `0o600` (owner read+write only). On Windows, file permission hardening is a best-effort no-op due to differing ACL semantics; NTFS access control lists should be configured separately for production deployments.

## Timeout and Retry Policy

All three provider adapters (OpenAI-compatible, Ollama, Gemini) configure a 30-second client timeout and catch `TimeoutError` specifically, raising a generic `RuntimeError` with a sanitized message (no API keys or raw exception details). The SDK-level `max_retries=2` setting performs transparent HTTP-level retries for transient connection failures; it does not re-execute actions or tool calls. No application-level retry is implemented for any action, as retries could re-execute non-idempotent operations (app launches, text input).
