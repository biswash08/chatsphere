# Delivery & Read Receipts

Phase 7 adds per-message delivery and read receipts on top of the conversation
read pointer. Receipts are stored in `message_receipts`, one row per
`(message_id, user_id)`.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/messages/{id}/delivered` | Mark the message as delivered to you |
| POST | `/messages/{id}/read` | Mark the message as read by you |
| GET | `/messages/{id}/receipts` | List receipts for the message (members) |

`POST .../delivered` records `delivered_at` only. `POST .../read` records both
`delivered_at` (if missing) and `read_at`. Both calls are idempotent and never
clear an existing timestamp, so calling `delivered` after `read` is harmless.

```json
{
  "success": true,
  "message": "Read receipt recorded.",
  "data": {
    "message_id": "…",
    "user_id": "…",
    "username": "bob",
    "delivered_at": "2026-01-01T12:00:00Z",
    "read_at": "2026-01-01T12:00:05Z"
  }
}
```

`GET .../receipts` returns every recorded receipt for the message:

```json
{
  "message_id": "…",
  "receipts": [
    {
      "message_id": "…",
      "user_id": "…",
      "username": "bob",
      "delivered_at": "…",
      "read_at": "…"
    }
  ]
}
```

## Access control

Only conversation members can record or list receipts. Non-members and requests
against missing or soft-deleted messages receive `404`, so the API does not
reveal whether a message exists.

## Real-time events

When a receipt changes, a `receipt.updated` event is published to every member:

```json
{
  "type": "receipt.updated",
  "data": {
    "message_id": "…",
    "user_id": "…",
    "username": "bob",
    "delivered_at": "…",
    "read_at": "…"
  }
}
```

Repeated calls that do not change timestamps publish nothing.

## Relationship to the conversation read pointer

`POST /conversations/{id}/read` still advances `conversation_members.last_read_at`
and broadcasts `read.receipt` with the conversation-level pointer (used for
unread badges). Per-message receipts are finer-grained and intended for message
tick indicators ("delivered", "read by N").
