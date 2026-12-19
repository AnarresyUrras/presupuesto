# Financial spaces (SPACE-01 and SPACE-02)

A verified account receives one personal space lazily on its first authenticated space request. A partial unique index and an immediate SQLite transaction prevent duplicate personal spaces. Shared spaces have one owner and may have multiple members. Personal spaces cannot have members.

## API

- GET /api/spaces: authenticated snapshot of accessible metadata and active space ID.
- POST /api/spaces: create a shared space with a trimmed name of 1–100 characters.
- POST /api/spaces/active: select an accessible space by integer ID.
- POST /api/spaces/invite: owner issues an invitation for space_id and email; returns 202 on provider acceptance.
- POST /api/spaces/accept: verified recipient accepts a token; returns the space ID.
- POST /api/spaces/revoke: owner revokes a pending invitation by space_id and email.
- POST /api/spaces/remove-member: owner removes a member by space_id and member_id.
- POST /api/spaces/leave: member leaves a shared space by space_id.
- POST /api/spaces/members: returns the caller's role; only the owner receives member IDs, emails and pending invitation emails and expiry timestamps.

All routes require HTTPS and a valid verified-user session. POST requests also require the configured origin, JSON and the session CSRF token. Authorization is checked within the storage transaction. Active selection belongs to a session, defaults to the personal space, and is removed when the session is deleted. Expired sessions cannot access spaces. Removing or leaving a membership clears that space selection across all affected user sessions.

## Invitation lifecycle

Invitations use random 256-bit tokens, stored only as SHA-256 digests in the authentication database. Tokens expire after seven days, are bound to the normalized recipient email, and are consumed atomically with membership creation. Reissuing an invitation invalidates its predecessor. Revocation deletes the pending token. Owners cannot invite themselves or existing members.

The Brevo adapter sends the link with its token in the URL fragment. The invitation page removes the fragment from browser history and retains the token in memory only. Login or registration opens in another tab; the recipient returns to the invitation tab, refreshes session status and explicitly accepts. Reloading or closing that tab requires reopening the original email link. A provider failure leaves the newly issued invitation pending; reissuing replaces it. Provider acceptance does not prove delivery.

Invitation quota is reserved after authorization in the same transaction as issuance: 30 per IP, 30 per owner and five per owner/recipient within five minutes. Unauthorized requests do not consume quota. The HTTP handler always supplies the client address; direct internal store calls may omit it for isolated tests. Address and email scope values are stored in the authentication database. Verify proxy address handling before deployment. Shared IPs and provider-wide quota exhaustion remain possible.

## Boundaries

Metadata lives in the authentication SQLite database. No financial records are created or accessed. Financial routes remain disabled until isolation is implemented and reviewed. Existing desktop behavior is unchanged.

Ownership and membership govern listing and selection. Active selection is not itself an authorization grant. Future financial requests must explicitly identify and authorize their target space to avoid cross-tab selection races. Financial permissions, space rename/deletion and management UI remain outside this ticket.

Space creation is not currently quota-limited; assess resource abuse before public registration. Expired session selections remain until session cleanup. The personal space is provisioned on first space access, not at registration.

Tests use synthetic users and temporary databases. Browser authentication tests use a temporary TLS certificate and isolated loopback HTTPS; certificate verification is bypassed only in the test browser context. Mail tests mock provider transport. Actual invitation delivery, public TLS termination and production deployment remain unverified. Deployment and production migration are outside this ticket.
