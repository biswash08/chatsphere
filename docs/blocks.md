# User Blocking

Phase 7 exposes management endpoints for the existing directed block
relationship (`user_blocks`). Blocking is directional: Alice blocking Bob does
not imply Bob blocks Alice, but the messaging rules apply in both directions.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/blocks/{user_id}` | Block a user |
| DELETE | `/blocks/{user_id}` | Unblock a user |
| GET | `/blocks` | List users you have blocked |

Blocking is idempotent: the first request returns `201`, repeats return `200`.
Both return the blocked user's public profile plus `blocked_at`:

```json
{
  "success": true,
  "message": "User blocked.",
  "data": {
    "user_id": "…",
    "username": "bob",
    "full_name": "Bob Example",
    "avatar_url": null,
    "blocked_at": "2026-01-01T12:00:00Z"
  }
}
```

`GET /blocks` returns an array of those objects, newest first. `DELETE` always
returns `204`, including when no block existed.

## Validation

| Case | Status |
|---|---|
| Blocking yourself | `400` |
| Blocking a missing/inactive user | `404` |
| Unknown block on delete | `204` (idempotent) |

## Effects on messaging

A block between two users (in either direction) prevents:

- creating a new direct conversation (`403`),
- sending messages in an existing direct conversation (`403`),
- sending attachments in that direct conversation (`403`).

Group conversations are unaffected by blocks. Unblocking immediately restores
the ability to create a direct conversation and send direct messages.

## Privacy

The API never tells the caller whether the other party has blocked them; blocked
actions simply fail with `403` or `404` as described above.
