# Attachments & Media

Phase 6 adds image and file attachments. Uploads use `multipart/form-data`;
downloads are always authorised API calls, never static file serving.

## Configuration

| Setting | Default | Meaning |
|---|---|---|
| `MEDIA_ROOT` | `media` | Local directory for attachment bytes |
| `MAX_UPLOAD_SIZE_BYTES` | `10485760` (10 MiB) | Per-file upload limit |

Files are stored under `MEDIA_ROOT/<conversation_id>/<random>.<ext>`. The
`storage_key` is opaque; clients never construct paths themselves.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/conversations/{id}/messages/attachments` | Send an attachment message |
| GET | `/attachments/{id}` | Download an attachment (members only) |

### Upload

```
POST /api/v1/conversations/{id}/messages/attachments
Content-Type: multipart/form-data

file:        <required binary>
caption:     <optional text, max 4000 chars>
reply_to_id: <optional message UUID>
```

The message type is inferred from the uploaded MIME type: `image/*` becomes an
`image` message; anything else becomes a `file` message. The response is a
`MessagePublic` whose `attachments` array contains the new attachment, including
a ready-to-use `download_url`.

Uploads are validated before any row is written:

- the caller must be a conversation member (`404` otherwise),
- blocked users cannot attach to a direct conversation (`403`),
- empty files are rejected (`400`),
- files larger than `MAX_UPLOAD_SIZE_BYTES` are rejected (`400`),
- `reply_to_id`, when supplied, must reference a live message in the same
  conversation (`400`).

On a database failure the stored file is removed so no orphan bytes remain.

### Download

```
GET /api/v1/attachments/{attachment_id}
Authorization: Bearer <access token>
```

The caller must still be a member of the conversation and the message must not
be soft-deleted; otherwise the API returns `404` (it does not reveal whether the
attachment exists). Successful responses stream the original bytes with the
stored MIME type and `Content-Disposition: attachment; filename="..."`.

## Message responses

`MessagePublic.attachments` is an array of:

```json
{
  "id": "…",
  "file_name": "diagram.png",
  "mime_type": "image/png",
  "file_size": 20480,
  "download_url": "/api/v1/attachments/…",
  "created_at": "2026-01-01T12:00:00Z"
}
```

Attachment messages are delivered to members with the same `message.created`
WebSocket event as text messages.
