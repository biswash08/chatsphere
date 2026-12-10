# Real-time WebSocket layer

ChatSphere exposes a single multiplexed WebSocket endpoint for server-pushed
events. Connections are authenticated with a short-lived, single-use ticket and
fanned out across API instances through Redis pub/sub.

```
ws://<host>/api/v1/ws?ticket=<ticket>
```

## Handshake

1. The client calls `POST /api/v1/auth/ws-ticket` with its access token. The
   server stores `ws_ticket:<ticket>` → user id in Redis with a
   `WS_TICKET_TTL_SECONDS` TTL (default 30 s).
2. The client opens the WebSocket with `?ticket=<ticket>`.
3. The server consumes the ticket atomically with Redis `GETDEL`. Missing,
   expired or already-used tickets are rejected before the handshake completes
   (close code `4401`).
4. On success the server accepts, registers the connection and sends a
   `connected` event containing the user id and connection id.
5. If this is the user's first live connection, an `online` presence event is
   broadcast to every instance.

## Message envelope

Every frame is a JSON object:

```json
{ "type": "event_name", "data": { "...": "..." } }
```

### Server → client

| Type | Meaning |
|---|---|
| `connected` | Handshake accepted; includes `user_id`, `connection_id` |
| `ping` | Server heartbeat; clients may ignore it |
| `pong` | Reply to a client `ping`; includes `timestamp` |
| `presence` | `{user_id, status}` where status is `online` or `offline` |
| `typing` | `{conversation_id, user_id, is_typing}` relayed to other members |
| `error` | Malformed/unsupported client frame |
| *application events* | Relayed from Redis pub/sub (e.g. `message`, `reaction`, `receipt.updated`) |

### Client → server

| Type | Behaviour |
|---|---|
| `ping` | Server responds with `pong` |
| `pong` | Acknowledges a server heartbeat (no reply) |
| `typing` | `{conversation_id, is_typing}`; validated for membership and relayed |

Unsupported types and invalid JSON receive an `error` event; the connection stays
open.

## Typing indicators

Typing state is ephemeral and never stored. Clients can signal it either over the
WebSocket or with a plain HTTP call:

```json
{ "type": "typing", "data": { "conversation_id": "...", "is_typing": true } }
```

```
POST /api/v1/conversations/{id}/typing
{ "is_typing": true }
```

Both paths verify that the caller is a conversation member and then publish a
`typing` event to every other member (never the sender). Clients should throttle
updates (for example at most once every few seconds) and send `is_typing: false`
when the input is cleared or the message is sent.

## Presence

Presence is stored in Redis as a sorted set per user,
`presence:user:<user_id>`, whose members are connection ids and whose scores are
expiry timestamps.

- Registering a connection refreshes the set and reports whether the user was
  previously offline (`0 → 1`).
- Heartbeats extend each connection's expiry (`ZADD ... XX`), so crashed
  instances naturally expire.
- Removing the last live connection (`1 → 0`) marks the user offline and deletes
  the key.

Because counts live in Redis, a user connected to two API instances is correctly
reported as online until *both* connections expire or close.

## Cross-instance fan-out

`EventBus` subscribes to the `WS_PUBSUB_CHANNEL` channel (default `ws:events`)
and forwards messages to local connections. Two envelope scopes are supported:

```json
{ "scope": "user", "target": "<user id>", "event": { "type": "...", "data": {} } }
{ "scope": "broadcast", "event": { "type": "...", "data": {} } }
```

To push an event from any module or worker:

```python
from app.websocket.container import event_bus
from app.websocket.events import envelope

await event_bus.publish_to_user(user_id, envelope("message", {"id": "..."}))
await event_bus.broadcast(envelope("maintenance", {"message": "..."}))
```

The listener reconnects with a short delay if Redis drops, so a transient outage
does not permanently disable delivery. Pub/sub is best-effort: it delivers to
whichever instances are connected at publish time.

## Heartbeat and timeouts

| Setting | Default | Effect |
|---|---|---|
| `WS_HEARTBEAT_SECONDS` | 30 | Server emits a `ping` this often and refreshes presence |
| `WS_IDLE_TIMEOUT_SECONDS` | 90 | No client frame for this long → close `4408` |

If the heartbeat send or presence refresh fails, the connection is closed with
`1011` (internal error).

## Close codes

| Code | Reason |
|---|---|
| `4401` | Missing, expired or already-used ticket |
| `4408` | Idle timeout |
| `1011` | Heartbeat/internal failure |

Clients should reconnect after a `4401` by requesting a new ticket with their
access token.

## Configuration

| Setting | Default |
|---|---|
| `WS_TICKET_TTL_SECONDS` | 30 |
| `WS_HEARTBEAT_SECONDS` | 30 |
| `WS_IDLE_TIMEOUT_SECONDS` | 90 |
| `WS_PUBSUB_CHANNEL` | `ws:events` |

## Testing

`tests/integration/test_websocket.py` exercises the endpoint with Starlette's
`TestClient` (so the lifespan and event-bus listener run) and a synchronous Redis
client for seeding tickets and publishing events. Covered cases: handshake,
single-use tickets, unknown tickets, ping/pong, presence online/offline,
Redis presence bookkeeping, targeted pub/sub delivery, broadcast delivery, and
error handling for malformed/unsupported frames.

## Scope

This phase provides the transport, authentication, presence and fan-out
primitives. Conversation and message modules layer typed application events on
top (messages, reactions, receipts, notifications, typing) through the same
`EventBus`. Typing and read-receipt details are documented in
[realtime typing above](#typing-indicators) and [receipts.md](receipts.md).
