# Message Search

Phase 7 adds case-insensitive substring search over the messages of a single
conversation. Search results are ordered newest first and use the same keyset
pagination as message history.

## Endpoint

| Method | Path | Purpose |
|---|---|---|
| GET | `/conversations/{id}/messages/search` | Search messages in the conversation |

| Query | Default | Meaning |
|---|---|---|
| `q` | required | Search text (1–100 characters) |
| `limit` | `20` | Page size (1–100) |
| `before` | – | Cursor: return matches older than this message id |

```
GET /api/v1/conversations/{id}/messages/search?q=hello&limit=20
Authorization: Bearer <access token>
```

## Behaviour

- Matching is case-insensitive and substring-based (`ILIKE '%q%'`).
- `%`, `_` and `\` in the query are escaped, so they are treated literally.
- Soft-deleted messages are excluded.
- Results include reactions and attachments exactly like history responses.
- The response is a standard `MessagePage`:

```json
{
  "success": true,
  "message": "Search results retrieved.",
  "data": {
    "items": [ { "id": "…", "content": "hello again", "…": "…" } ],
    "next_cursor": "…",
    "has_more": true
  }
}
```

To fetch the next page, pass `next_cursor` as `before` with the same `q`.

## Access control

Only conversation members may search; everyone else receives `404`. A blank
query (after trimming) is rejected with `400`. A `before` cursor that does not
belong to the conversation is rejected with `400`.

## Indexing note

Search currently relies on sequential scans filtered by `conversation_id`. For
large histories, add a PostgreSQL trigram (`pg_trgm`) or `tsvector` index in a
future migration; the endpoint contract will not change.
