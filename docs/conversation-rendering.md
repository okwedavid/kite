# Conversation and response rendering

## What changed

The previous chat kept turns in each component and waited for a JSON response from `/api/v1/chat`. It had no conversation schema, user accounts, streaming transport, or Markdown parser. Citations were separate `{label,url,signal_id}` records and the UI placed raw answer text in a paragraph. Signal evidence used a generic metadata renderer.

## Conversation and transport

- `frontend/conversation.tsx` owns workspace history, draft, in-flight turn and retry state. `ConversationProvider` is mounted above routing; the floating assistant and full-page Chat use the same provider. Brief and simulation widgets send scoped requests without adding those turns to the workspace history.
- The browser stores only an anonymous, random bearer token. The server hashes it and stores the latest 40 turns in SQLite. There are no application user accounts or cross-device login. Anyone who can use the same browser profile can access its conversation; on shared devices, use a separate browser profile or clear KITE site data to disconnect that browser. Do not enter confidential data. Clearing site data is not a server-side deletion request.
- `GET /api/v1/conversation` loads history; `POST /api/v1/conversation` uses a stable client message ID for idempotent retries. `POST /api/v1/chat/stream` returns scoped responses. Both POSTs stream newline-delimited JSON, carrying `delta` events and an authoritative `complete` message, or an `error` event. Existing stateless `/api/v1/chat` callers remain supported. KITE's local engine composes its cited answer and commits a persistent turn before emitting chunks; it does not have an external model generating tokens. Network intermediaries may coalesce chunks.
- Chat history survives navigation and refresh against the same database. Render's free filesystem is ephemeral: it **does not** guarantee history across service restarts or deployments. Mount a persistent disk and point `KITE_DATABASE_URL` at it for service-lifetime durability.

## Evidence retrieval

The local engine supports familiar regional place names, UTC date filters and relative windows. It ranks bounded published records, collapses likely duplicates for presentation, and uses visible prior citations for relevant follow-ups. Comparisons describe shared wording and coverage without assuming agreement or independence. Areas are stored metadata or text matches, not newly inferred coordinates. The answer is limited to what the database and contributing feeds contain; it is not live emergency coverage.

## Render and extend

`frontend/message-renderer.tsx` renders answers with React Markdown and GitHub-flavored Markdown. Raw HTML is disabled, image URLs are not fetched, and links accept only HTTP(S) or the renderer's local footnotes. Highlighting uses a small set of registered languages and escaped React nodes. In-progress and legacy answers use Markdown; a completed response can provide validated `signals`, `markdown`, `notice`, `metrics`, or `table` blocks. Invalid block sets fall back to the complete original answer. Put qualifications in a `notice` or `markdown` block alongside structured results so they remain visible in either representation. To add a block, update the contract, frontend validator and renderer, and test malformed and valid inputs. `frontend/ui.tsx` shows compact signal facts and keeps non-redundant provenance behind Technical details. No source data is changed by rendering.

`frontend/chat.css`, `message-renderer.css`, and `signal.css` contain layout and theme styles. The transcript hides its scrollbar without disabling scrolling. Focus, status, links and positive verification cannot rely on color alone. Tests cover the wire contract and token isolation, rendering and unsafe links, and browser navigation and refresh.
