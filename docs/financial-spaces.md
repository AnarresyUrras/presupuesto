# Financial spaces (SPACE-01)

A verified account receives one personal space lazily on its first authenticated space request. A partial unique index and an immediate SQLite transaction prevent duplicate personal spaces. Shared spaces currently have one owner; membership and invitations are deferred to SPACE-02.

## API

- GET /api/spaces: authenticated snapshot of accessible metadata and active space ID.
- POST /api/spaces: create a shared space with a trimmed name of 1–100 characters.
- POST /api/spaces/active: select an accessible space by integer ID.

All routes require HTTPS and a valid verified-user session. POST requests also require the configured origin, JSON and the session CSRF token. Authorization is checked within the storage transaction. Active selection belongs to a session, defaults to the personal space, and is removed when the session is deleted. Expired sessions cannot access spaces.

## Boundaries

Metadata lives in the authentication SQLite database. No financial records are created or accessed. Financial routes remain disabled until isolation is implemented and reviewed. Existing desktop behavior is unchanged.

Ownership is currently the only access rule; future membership authorization must be applied consistently to listing, selection and financial operations. The active selection is not itself an authorization grant. A future financial request must explicitly identify and authorize its target space to avoid cross-tab selection races.

Space creation is not currently quota-limited; assess resource abuse before public registration. Expired session selections remain until session cleanup. The personal space is provisioned on first space access, not at registration. No invitation, deletion, rename or space-management UI is included.

Tests use synthetic users and temporary databases. Deployment and production migration are outside this ticket.
