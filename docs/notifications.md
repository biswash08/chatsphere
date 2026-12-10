# Notifications

Phase 6 adds an in-app notifications inbox. Notifications are created when a
message is sent to a conversation and are delivered live over WebSockets.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/notifications` | List your notifications, newest first |
| POST | `/notifications/{id}/read` | Mark one notification as read |
| POST | `/notifications/read-all` | Mark every notification as read |

`GET /notifications` accepts:

| Query | Default | Meaning |
|---|---|---|
| `unread_only` | `false` | Only return unread notifications |
| `limit` | `20` | Page size (1–100) |
| `offset` | `0` | Number of notifications to skip |

```json
{
  "success": true,
  "message": "Notifications retrieved.",
  "data": {
    "items": [
      {
        "id": "…",
        "type": "mention",
        "title": "alice mentioned you",
        "body": "@bob please review",
        "payload": {
          "conversation_id": "…",
          "message_id": "…"
        },
        "is_read": false,
        "created_at": "2026-01-01T12:00:00Z"
      }
    ],
    "total": 1,
    "unread_count": 1
  }
}
```

`total` reflects the active filter (`unread_only`); `unread_count` is always the
caller's full unread count.

## When notifications are created

When a message (including an attachment message) is sent:

- the sender never receives a notification for their own message,
- every other member receives a `message` notification,
- members whose username is `@mentioned` receive a `mention` notification
  instead,
- muted members (`conversation_members.is_muted`) are skipped **unless** they are
  mentioned.

Mentions are detected with `@username` (3–32 letters, digits or underscores,
case-insensitive). The notification body is the first 200 characters of the
message, or `"Sent an attachment."` for captionless files.

## Real-time delivery

Each committed notification is pushed to its owner:

```json
{ "type": "notification.created", "data": { "id": "…", "type": "message", … } }
```

The payload matches `NotificationPublic` exactly, so clients can prepend it to
their local list and increment the unread badge without refetching.
