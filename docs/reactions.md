# Reactions

Phase 6 adds emoji reactions to messages. All routes live under `/api/v1` and
require a Bearer access token. Only conversation members may react, and deleted
messages cannot be reacted to.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/messages/{id}/reactions` | Add a reaction (idempotent) |
| DELETE | `/messages/{id}/reactions?emoji=...` | Remove one of your reactions |
| GET | `/messages/{id}/reactions` | List aggregated reaction counts |

A reaction is the triple `(message_id, user_id, emoji)`, enforced by a unique
constraint. Adding the same emoji twice is idempotent: the first request returns
`201`, repeats return `200`, and the stored count does not change.

## Response shape

```json
{
  "success": true,
  "message": "Reactions retrieved.",
  "data": [
    { "emoji": "👍", "count": 2, "reacted_by_me": true }
  ]
}
```

`count` is the number of distinct users who chose that emoji for the message.
`reacted_by_me` reflects the caller. Reactions are also embedded in every
`MessagePublic` returned by the history endpoint, so clients can render them
without extra requests.

## Real-time events

Every change is broadcast to all conversation members (including the actor):

| Event | Payload |
|---|---|
| `reaction.added` | `message_id`, `conversation_id`, `user_id`, `emoji`, `count` |
| `reaction.removed` | `message_id`, `conversation_id`, `user_id`, `emoji`, `count` |

Clients should replace the message's reaction list for that emoji with the new
`count`, or simply refetch the message when convenient.

## Validation

- `emoji` is required and limited to 32 characters.
- The message must exist, belong to a conversation the caller is in, and not be
  soft-deleted; otherwise the API returns `404`.
