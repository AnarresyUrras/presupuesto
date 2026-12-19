# Account authentication and transactional email

## Configuration

Set these environment variables outside the repository:

- PRESUPUESTO_CLOUD_DB: absolute persistent database path outside the repository.
- PRESUPUESTO_ORIGIN: exact HTTPS origin, without a trailing slash.
- PRESUPUESTO_MAIL_API_KEY: restricted Brevo API key with transactional email access.
- PRESUPUESTO_MAIL_FROM: verified sender email address, without a display name.
- PRESUPUESTO_REGISTRATION_ENABLED: keep disabled unless explicitly testing registration.

Never commit credentials or real financial data. Rotate expired or compromised keys. Brevo may rewrite a consumer-email sender address; inspect delivered messages. Disable link tracking where supported and verify that token fragments survive delivery.

## Security and operational limitations

Verification tokens expire after 24 hours; reset tokens after 30 minutes. Tokens are hashed at rest and single-use. A new request invalidates the previous token, including when delivery fails. Password reset revokes existing sessions. Registration requires mailbox ownership before choosing a password.

Public responses are neutral for valid registration and recovery requests, but synchronous email delivery can reveal account existence through timing. Resolve or explicitly assess this risk before public registration. Rate limits are per operation, address and normalized email; shared addresses and targeted throttling remain limitations. Verify trusted proxy address handling in the deployed environment. Restrict access to authentication database files and backups, which contain account and rate-limit information.

Mail failures are logged without message bodies, tokens or credentials. No automatic retry is implemented. A successful provider response is not proof of delivery.

## Validation and rollout

The user confirmed 68 backend tests and five browser tests before the provider migration, and the expanded authentication browser scenario passed subsequently. The user also confirmed real Brevo delivery from the local adapter and a standalone PythonAnywhere HTTPS API request. These checks do not establish integrated WSGI deployment behavior.

Run the complete backend and browser suites after the provider migration. Before public deployment, validate real HTTPS, secure cookies, origin checks, proxy handling, email link integrity, sender identity and delivery in an isolated synthetic environment. Financial endpoints remain disabled until authorization, isolation, security review and backup/restore work is complete. Do not upload the original database.
