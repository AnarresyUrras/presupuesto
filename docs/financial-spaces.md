# Financial spaces (SPACE-01 through SPACE-04)

> These are the historical implementation and test notes for SPACE-01 through SPACE-04. For the later private deployment, current rollout status and remaining operational risks, see [cloud-wsgi.md](cloud-wsgi.md). The gate statements below describe the scope at the time of those tickets.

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

Metadata lives in the authentication SQLite database. Financial records are stored separately per space. Cloud financial access is disabled by default. Existing desktop behavior is unchanged.

Ownership and membership govern listing and selection. Active selection is not itself an authorization grant. Financial requests must explicitly identify and authorize their target space to avoid cross-tab selection races. Space rename/deletion remain outside scope. SPACE-04 adds management UI.

Space creation is not currently quota-limited; assess resource abuse before public registration. Expired session selections remain until session cleanup. The personal space is provisioned on first space access, not at registration.

Tests use synthetic users and temporary databases. Browser authentication tests use a temporary TLS certificate and isolated loopback HTTPS; certificate verification is bypassed only in the test browser context. Mail tests mock provider transport. Actual invitation delivery, public TLS termination and production deployment remain unverified. Deployment and production migration are outside this ticket.

## Financial API (SPACE-03)

Set PRESUPUESTO_FINANCIAL_ENABLED=true only in an isolated test environment until deployment approval. The root financial UI additionally requires PRESUPUESTO_UI_ENABLED=true. The health endpoint reports the configuration flag, not a database readiness check.

Every allowed financial request requires HTTPS, a verified session cookie, X-Space-ID (positive integer) and X-CSRF-Token, including GET requests because recurring generation can write data. Non-GET requests also require the configured origin. POST and PUT require JSON with a maximum body of 64 KiB, or 8 MiB for imports. Unknown routes are not dispatched. Owners and members have the same financial permissions, including destructive operations within their authorized space.

Financial files are stored under the server-controlled sibling directory <cloud database filename>.spaces, named space-<id>.sqlite. Initialization occurs in a temporary file followed by an integrity check and exclusive hard-link publication. Existing files are never replaced during provisioning. The ContextVar database binding is restored after each operation; the desktop default is unchanged.

An immediate transaction on the authentication database holds membership and session authorization throughout the financial handler. This serializes financial requests and membership changes across spaces and can cause lock contention. It does not provide a distributed transaction across authentication and financial databases.

## Rollout limitations

- Keep the storage directory private and outside the repository. Validate filesystem permissions, hard-link support and multi-process behavior on the hosting platform.
- Review malformed input, Excel decompression and worksheet limits, recurring date ranges, request timeouts, error handling and storage quotas before enabling public access.
- Do not reuse space identifiers while their financial files exist; future space deletion must address file lifecycle.
- Legacy SQLite migration is out of scope. Start with empty spaces and reimport Excel data. Backup and restore are tracked in #31.
- Local synthetic tests cover cross-space reads, writes, wipes, import replacement, recurring generation, membership/session revocation and concurrent requests in threads. Production deployment, cross-process load and backup recovery are not validated by these tests.

## Browser UI (SPACE-04)

Both PRESUPUESTO_FINANCIAL_ENABLED and PRESUPUESTO_UI_ENABLED must be true to serve the cloud financial shell over HTTPS. Keep both disabled in production until the security and deployment gates are completed. The desktop entry point is unchanged.

The browser loads the session and authorized space snapshot before financial initialization. Each document pins its space ID and CSRF token; changing the session selection in another tab does not retarget existing financial requests. Switching is blocked during pending requests or open dialogs, hides the previous financial sections during selection, and reloads the document on success. A rejected switch restores the previous view. Creating a shared space preserves the current selection.

The management dialog exposes owner-only member listing, invitations, revocation and removal, or member-only departure. Destructive membership operations require in-app confirmation. The server remains the authorization authority. Logout revokes the session and clears the browser view. Financial HTTP 401 redirects to login; HTTP 403 and GET 400 clear the view. Restored back-forward cache documents reload.

### Validation and remaining risks

Browser contract tests cover switching, pending requests, failed selection, owner management, member departure and stale-tab denial. Integrated loopback HTTPS tests exercise actual WSGI, separate temporary SQLite files, independent browser sessions, invitation acceptance and membership revocation. Email delivery is mocked; no production data is used.

Revocation is detected on the next relevant request, not pushed instantly. An idle tab may retain previously authorized data until then. Ambiguous network failures during selection or creation can leave server state changed even when the browser reports an error; reload to reconcile. A failed invitation delivery can leave a pending invitation. Browser history behavior across engines and actual mobile devices requires further validation. The external Chart.js dependency, service-worker behavior, comprehensive error handling, resource limits and production proxy configuration must be reviewed before rollout (#30, #32, #33). No production deployment or legacy database migration is included.
