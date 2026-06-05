# Feature: Password Reset

## Requirements

1. `POST /password-reset` with a valid email address returns HTTP 202 and enqueues exactly one email.
2. A password-reset token may only be used once; a second attempt with the same token returns HTTP 400.
3. Tokens expire after exactly 24 hours.
