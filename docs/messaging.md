# Conversations & Messaging

Phase 5 adds the conversation and message APIs on top of the WebSocket transport.
All routes live under `/api/v1` and require a Bearer access token.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/conversations/direct` | Start or reopen a 1:1 conversation |
| POST | `/conversations/groups` | Create a group conversation |
| GET | `/conversations` | List the caller's conversations |
| GET | `/conversations/{id}` | Conversation detail with members |
| PATCH | `/conversations/{id}` | Rename/update a group (admin) |
| POST | `/conversations/{id}/members` | Add a member (admin) |
| DELETE | `/conversations/{id}/members/{user_id}` | Remove a member or leave |
| POST | `/conversations/{id}/read` | Mark conversation as read |
| POST | `/conversations/{id}/messages` | Send a text message |
| POST | `/conversations/{id}/messages/attachments` | Send an image/file (see [media.md](media.md)) |
| GET | `/conversations/{id}/messages` | List messages, newest first |
| PATCH | `/messages/{id}` | Edit your message |
| DELETE | `/messages/{id}` | Soft-delete a message |

## Direct conversations

Direct conversations are uniquely identified by a deterministic
`direct_key = "<smaller uuid>:<larger uuid>"`, so exactly one exists per pair of
users. Creating one is idempotent:

- `201` when a new conversation is created,
- `200` with the same conversation when it already exists (either participant may
  call the endpoint).

Starting a direct conversation with yourself returns `400`. If either user has
blocked the other, creation returns `403` without revealing who blocked whom.

## Groups

`POST /conversations/groups` takes a `name`, optional `description`, and a
non-empty `member_ids` list. The caller becomes the `owner`; everyone else is a
`member`. Self-ids in `member_ids` are ignored and duplicates are collapsed. A
group without any other member is rejected.

### Roles and permissions

| Action | Member | Admin | Owner |
|---|---|---|---|
| View / send / read | yes | yes | yes |
| Update group metadata | no | yes | yes |
| Add members | no | yes | yes |
| Remove members | no | members only | admins and members |
| Leave | yes | yes | only when sole remaining member |

- Non-members receive `404` for every conversation-scoped operation (the API does
  not reveal that a conversation exists).
- The owner cannot leave while other members remain (`403`); transfer ownership
  first. When the last member leaves, the group is deleted.
- Membership changes are only supported for groups; direct conversations are
  fixed at two participants.

## Sending messages

`POST /conversations/{id}/messages` accepts `content` (1-4000 characters) and an
optional `reply_to_id` that must reference a live message in the same
conversation. Message type is `text` in this phase; attachments are added later.

Rules:

- The sender must be a member (`404` otherwise).
- In direct conversations, if either participant has blocked the other, sending
  returns `403`.
- Whitespace-only content is rejected (`400`).
- Sending bumps the conversation's `updated_at`, which drives list ordering.

## Reading messages and pagination

`GET /conversations/{id}/messages` returns messages newest first using keyset
pagination on `(created_at, id)`:

- `limit` defaults to 50 (1-100).
- `before=<message id>` returns messages older than that cursor.
- The response is `{items, next_cursor, has_more}`; pass `next_cursor` as the
  next `before` value. `next_cursor` is `null` when no older page exists.

Soft-deleted messages are excluded from history; connected clients hide them on
the `message.deleted` event.

## Edit and delete

- **Edit** (`PATCH /messages/{id}`): sender only, sets `edited_at`. Others receive
  `403`.
- **Delete** (`DELETE /messages/{id}`): sender or a group admin/owner. Deletion is
  soft (`deleted_at` set, content cleared); the row is retained for consistent
  pagination and audit. Already-deleted messages return `204` idempotently.

## Read state and unread counts

`POST /conversations/{id}/read` accepts an optional `last_message_id`. When
omitted it marks the conversation read up to the latest message. The member's
`last_read_at` is set to that message's `created_at` and
`last_read_message_id` to its id.

Unread count for a conversation = number of non-deleted messages **not sent by
the user** with `created_at > last_read_at` (all such messages when the member has
never read). It is returned by the conversation list and by the read endpoint.

## Real-time events

Changes are pushed through the WebSocket `EventBus` to every member (the
connection layer is documented in
[realtime-websocket.md](realtime-websocket.md)). Event envelopes use
`{"type": ..., "data": ...}`:

| Event | Data |
|---|---|
| `message.created` | full message object |
| `message.updated` | full message object (with `edited_at`) |
| `message.deleted` | `{id, conversation_id}` |
| `read.receipt` | `{conversation_id, user_id, last_read_message_id, last_read_at}` |
| `conversation.created` | `{conversation_id, type, name?}` |
| `conversation.updated` | `{conversation_id}` |
| `conversation.member_added` | `{conversation_id, user_id}` |
| `conversation.member_removed` | `{conversation_id, user_id}` |

Events are best-effort fan-out; REST endpoints remain the source of truth and
clients should refetch on reconnect.

## Conversation list shape

Each list item includes `id`, `type`, `title`, `name`, `avatar_url`, timestamps,
`member_count`, `unread_count`, the `last_message` (or `null`), and the member
list. `title` is the group name, or the counterpart's full name/username for a
direct conversation.

## Testing

- `tests/integration/test_conversations_api.py` covers direct idempotency,
  self/blocked creation, group roles, add/leave rules, list rendering, and
  non-member access.
- `tests/integration/test_messages_api.py` covers send, keyset pagination,
  membership and block enforcement, edit/delete permissions and soft deletion,
  unread counts and cursor validation.
