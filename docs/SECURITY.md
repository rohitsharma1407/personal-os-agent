# Security

The model receives only allowlisted tool schemas. The router validates names and arguments; it does not provide arbitrary shell or file deletion tools. Sensitive actions use interactive confirmation.

ADB trust is device-local authorization, not a general authentication protocol. No unauthenticated control server or remote access layer is implemented. Do not add one without authenticated pairing, encryption, expiry, audit logging, and explicit user approval.

Do not store API keys, passwords, private tokens, or unnecessary personal content in shared memory.
