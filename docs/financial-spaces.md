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

## N26 statement import

In the cloud UI, open an authorized **shared** space, go to Movimientos and choose Importar N26. Select an existing cash account in that space and upload the N26 account-activity CSV (not the PDF monthly statement). The modern N26 export header is `Booking Date`, `Value Date`, `Partner Name`, `Partner Iban`, `Type`, `Payment Reference`, `Account Name`, `Amount (EUR)`, `Original Amount`, `Original Currency`, `Exchange Rate`. The importer uses the booking date and signed EUR amount, and builds the concept from counterparty name and payment reference. UTF-8 (including BOM), comma/semicolon/tab separators, CSV quoting and decimal point/comma are supported. Mixed-account files, invalid dates or amounts, unsupported headers, empty files, oversized files (>1 MiB) and >1,000 rows are rejected rather than partly imported. Counterparty IBAN and foreign exchange fields are ignored. Raw files are not retained, sent to third-party services, or included in repository fixtures.

Preview performs no transaction writes. Existing category rules suggest categories/tags; the user can amend categories or exclude rows. Incoming and outgoing amounts become income and expense respectively; transfers are not inferred without user input. The preview identifies possible duplicates based on same account, date and signed amount (including existing transfer effects). Possible duplicates are unchecked by default; exact previously imported source fingerprints are never selectable. Repeated otherwise identical rows use occurrence ordinals, preserving multiplicity in full-period exports. Overlapping narrower exports without unique bank transaction IDs can be inherently ambiguous. A warning appears for overlapping monthly aggregate imports, which cannot be reconciled automatically; no new rows are initially selected in that case.

Confirm re-parses the statement and recomputes the review fingerprint inside an immediate SQLite transaction, refusing a stale review and preventing duplicate concurrent confirmations. No existing records are replaced, modified or deleted. Import metadata uses the existing `tx.source` column with `import:n26:` plus a SHA-256 fingerprint and ordinal; the existing delete-imports command includes N26 imports. No database schema change or new table is needed. The account balance is not imported or overwritten. A date-only statement entry on the same day as a balance snapshot is treated as covered by the snapshot; review warns about these dates. The opening balance must be recorded separately if needed for net worth. Existing reserved-goal checks also apply to the atomic batch.

`POST /api/n26/preview` and `POST /api/n26/commit` require the same HTTPS, verified session, per-document space ID, origin, CSRF token and shared-space membership checks as the financial API. Personal spaces and the desktop entry point cannot use them. The original source file is transmitted only to the same-origin server for parsing; both preview and commit are POST and no-store. Tests use synthetic records exclusively, with real HTTPS WSGI and disposable databases on mobile Chromium as well as parser, duplicate, concurrency and authorization tests. Real bank statement import needs owner validation after rollout.

Repeated counterparty categories: the review has an editable category and a native dropdown of existing and newly entered categories. A deliberate category change suggests that category on other untouched rows with the same normalized N26 partner name; previously edited rows are not overwritten. The default checked 'Recordar categoría' option saves that exact merchant suggestion only for selected, successfully committed rows. Tags and generic rules remain independent; conflicting explicit remembered categories for the same merchant do not overwrite existing mappings. Suggestions are stored per shared space in the existing rule table (`n26-merchant:` namespace), clearly labeled and removable in Rules; category renaming keeps these suggestions aligned. Generic substring rules never apply this namespace to ordinary movements. No new schema migration.
If the same CSV is uploaded after a partial import, exact duplicate rows display their actual stored category; unanimous non-empty categories from those rows also suggest categories for remaining rows of the same normalized merchant, without recreating or changing already imported entries. Inferred suggestions can be remembered on confirmation. Conflicting prior categories are not guessed. The old review fingerprint remains accepted for an already-open pre-upgrade review only when its original fields still match; old clients do not create new suggestion rules.
