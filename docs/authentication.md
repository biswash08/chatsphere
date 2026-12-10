# Authentication & Authorization

ChatSphere uses short-lived **JWT access tokens** for stateless authorization and
long-lived **opaque refresh tokens** persisted (hashed) in PostgreSQL for
revocable sessions. All endpoints are mounted under `/api/v1/auth`.

## Token model

| Token | Format | Lifetime | Storage |
|---|---|---|---|
| Access token | JWT (HS256) | `ACCESS_TOKEN_EXPIRE_MINUTES` (default 15 min) | Client memory |
| Refresh token | 256-bit opaque URL-safe string | `REFRESH_TOKEN_EXPIRE_DAYS` (default 30 days) | `refresh_sessions.token_hash` (SHA-256) |
| Email verification | Opaque string | `EMAIL_VERIFICATION_EXPIRE_HOURS` (default 24 h) | `users.email_verification_token_hash` |
| Password reset | Opaque string | `PASSWORD_RESET_EXPIRE_MINUTES` (default 60 min) | `users.password_reset_token_hash` |
| WebSocket ticket | Opaque string | `WS_TICKET_TTL_SECONDS` (default 30 s) | Redis `ws_ticket:<ticket>` |

Access-token claims: `sub` (user UUID), `iat`, `exp`, `type="access"`. Decoding
rejects tokens with a missing/invalid signature, a non-access `type`, or a
missing required claim. Only the SHA-256 hash of every opaque token is stored,
so a database leak does not expose usable tokens.

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/auth/register` | — | Create an account; sends a verification token |
| POST | `/auth/login` | — | Authenticate with username or email; returns a token pair |
| POST | `/auth/refresh` | refresh token | Rotate the refresh token and issue a new pair |
| POST | `/auth/logout` | refresh token | Revoke a single refresh session |
| POST | `/auth/logout-all` | Bearer | Revoke every session for the current user |
| GET | `/auth/me` | Bearer | Return the authenticated user |
| POST | `/auth/password/forgot` | — | Send a password-reset token (enumeration-safe) |
| POST | `/auth/password/reset` | reset token | Set a new password; revokes all sessions |
| POST | `/auth/verify-email` | verification token | Mark the email as verified |
| POST | `/auth/ws-ticket` | Bearer | Issue a short-lived single-use ticket for the WS handshake |

Successful responses use the standard envelope
`{"success": true, "message": "...", "data": ...}`. Errors use
`{"success": false, "message": "...", "error_code": "...", "details": ...}`; a
`401` also includes `WWW-Authenticate: Bearer`.

## Flows

### Registration

1. Username is lowercased and the email is validated and lowercased.
2. Uniqueness is checked first; a duplicate returns `409 CONFLICT` with a
   generic message.
3. The password is hashed with **Argon2**.
4. A random verification token is generated, hashed, stored with its expiry, and
   delivered through `EmailService`.
5. The user is returned as `UserPublic` (never includes credentials).

### Login

The identifier may be a username or email. Unknown users still incur an Argon2
verification against a fixed dummy hash so response timing does not reveal
account existence. Unknown user, wrong password and inactive account all return
the same `401` message.

### Refresh rotation & reuse detection

Each login/refresh creates a new `refresh_sessions` row and returns a new opaque
refresh token. Refreshing marks the presented session `revoked_at` and issues a
replacement. If a **revoked** token is presented again, ChatSphere assumes theft
or replay and revokes **all** sessions for that user before returning `401`.
Expired sessions are rejected without issuing new tokens.

### Password reset

`/password/forgot` always returns the same message whether or not the account
exists. When it does, a hashed one-time token is stored and emailed. A valid
token sets the new Argon2 password, clears the token, and revokes every refresh
session.

### Email verification

`/verify-email` looks up the user by the token hash, checks expiry, sets
`is_verified = true`, and clears the stored token.

### WebSocket ticket

Browsers cannot set an `Authorization` header on a WebSocket handshake, so an
authenticated client first calls `/ws-ticket`. The ticket is stored in Redis as
`ws_ticket:<ticket>` → user id with a short TTL and is consumed exactly once
during the WebSocket handshake (see
[realtime-websocket.md](realtime-websocket.md)).

## Security notes

- **Password hashing**: Argon2 via `pwdlib[argon2]`; plaintext is never stored or
  logged.
- **Timing**: dummy verification equalises login timing for unknown accounts.
- **Enumeration**: registration/login/forgot responses avoid revealing whether an
  account exists.
- **Rate limiting**: fixed-window counters in Redis keyed by
  `ratelimit:<scope>:<client-ip>`. The limiter fails open if Redis is down so an
  outage does not take down auth.
- **Email transport**: `EmailService` is a stub that logs the purpose and, when
  `DEBUG=true`, the token. Real provider integration arrives in the
  notifications phase; tests bypass it.
- **Secrets**: `SECRET_KEY` must be replaced in production; the JWT algorithm is
  fixed to HS256.

## Configuration

| Setting | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | — (required) | JWT signing key |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 15 | Access-token lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS` | 30 | Refresh-session lifetime |
| `EMAIL_VERIFICATION_EXPIRE_HOURS` | 24 | Verification-token lifetime |
| `PASSWORD_RESET_EXPIRE_MINUTES` | 60 | Reset-token lifetime |
| `WS_TICKET_TTL_SECONDS` | 30 | WebSocket ticket TTL |
| `LOGIN_RATE_LIMIT` / `LOGIN_RATE_WINDOW_SECONDS` | 10 / 60 | Login limit per IP |
| `REGISTER_RATE_LIMIT` / `REGISTER_RATE_WINDOW_SECONDS` | 5 / 300 | Registration limit per IP |
| `REFRESH_RATE_LIMIT` / `REFRESH_RATE_WINDOW_SECONDS` | 30 / 60 | Refresh limit per IP |
| `PASSWORD_RESET_RATE_LIMIT` / `PASSWORD_RESET_RATE_WINDOW_SECONDS` | 5 / 300 | Forgot/reset limit per IP |

## Testing

Integration coverage lives in `tests/integration/test_auth_api.py` (registration,
login, `/me`, refresh rotation and reuse, logout, logout-all, enumeration-safe
forgot, reset, verify-email, ws-ticket and the rate limiter). Auth-API tests use
a real committed transaction against `chatsphere_test` and truncate tables plus
clear `ratelimit:*` / `ws_ticket:*` keys around each test.
