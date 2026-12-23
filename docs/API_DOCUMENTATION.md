# API

Start the API with `python -m legalmind serve`. An interactive version of this page, where every request can be tried, is at http://127.0.0.1:8000/docs.

All addresses below start with `/api/v1`. Every request except register, login and refresh needs this header:

```
Authorization: Bearer <access token>
```

## Try it

```powershell
$api = "http://127.0.0.1:8000/api/v1"
$login = @{ email = "you@example.com"; password = "a-long-password" } | ConvertTo-Json
$token = (Invoke-RestMethod "$api/auth/register" -Method Post -Body $login -ContentType "application/json").access_token
$headers = @{ Authorization = "Bearer $token" }
curl.exe -H "Authorization: Bearer $token" -F "file=@lease.pdf" "$api/documents"
$question = @{ question = "What is the notice period?" } | ConvertTo-Json
Invoke-RestMethod "$api/chat" -Method Post -Headers $headers -Body $question -ContentType "application/json"
```

## Accounts

| Request | Body | Reply |
|---|---|---|
| `POST /auth/register` | `email`, `password` (10 to 128 characters) | 201, tokens |
| `POST /auth/login` | `email`, `password` | tokens |
| `POST /auth/refresh` | `refresh_token` | new tokens. The old refresh token stops working |
| `POST /auth/logout` | | 204. The session ends at once |
| `GET /auth/me` | | `id`, `email`, `name`, `role`, `created_at` |
| `PATCH /auth/me` | `name`, `role`: `lawyer`, `student`, `researcher`, `business` or `other`. Both optional | the same as above |
| `POST /auth/password` | `current_password`, `new_password` | 204. Ends every other session |
| `POST /auth/password/forgot` | `email` | 202, the same reply for every address |
| `POST /auth/password/reset` | `token`, `password` | 204. Ends every session |
| `GET /auth/options` | | what this installation offers, such as web search and voice |

The web app uses `POST /auth/browser/register`, `/login`, `/session` and `/logout`. They keep the refresh token in a cookie that scripts cannot read, and return only the access token.

The access token lasts 15 minutes and the refresh token 14 days.

## Documents

| Request | Reply |
|---|---|
| `POST /documents`, form field `file` | 202. Processing continues in the background |
| `GET /documents` | All of your documents |
| `GET /documents/{id}` | One document. `status` is `processing`, `ready` or `failed` |
| `GET /documents/{id}/sections` | The text that was read, in order, with page numbers |
| `DELETE /documents/{id}` | 204. Removes the file and everything made from it |

PDF, DOCX, TXT and images are accepted, up to 20 MB. The type is checked from the content, not the file name.

## Chat

| Request | Purpose |
|---|---|
| `POST /chat` | Ask, and wait for the full answer |
| `POST /chat/stream` | The same as Server-Sent Events: `status`, `token`, then `done` with the full answer, or `error` |
| `POST /chat/approvals/{id}` | Answer a request for approval with `{"approved": true}` or `false` |
| `POST /transcriptions`, form field `file` | Turn a spoken question into text. It is returned for checking, not answered |
| `GET /conversations` | Your conversations |
| `GET /conversations/{id}` | Its messages |
| `DELETE /conversations/{id}` | 204 |

Body for a question:

| Field | Meaning |
|---|---|
| `question` | Up to 4000 characters |
| `conversation_id` | Continue a conversation. Leave out to start one |
| `web` | `true` allows a web search for this question. Default `false` |
| `document_ids`, `file_types`, `uploaded_after`, `uploaded_before` | See [filters](#filters) |

Reply, shortened:

```json
{
  "conversation_id": "…",
  "approval_id": null,
  "content": "Either party may end the lease with 60 days of notice [S1].",
  "citations": [
    {"marker": "S1", "document_id": "…", "filename": "lease.pdf", "page_start": 2, "page_end": 2, "text": "…", "url": null}
  ],
  "notes": [],
  "tools": ["legal_qa"],
  "model": "groq:openai/gpt-oss-120b",
  "used_fallback": false
}
```

- `approval_id` is set when the agent wants to delete something. Nothing happens until it is approved, and an approval works once, for 30 minutes.
- `notes` says what the reader should know, such as a step that failed or the words sent to a web search.
- A citation of a web page has a `url`, an empty `document_id` and page 0.

## Single tools

These run one tool without planning. Each returns `content`, `citations` and `notes`.

| Request | Body |
|---|---|
| `POST /questions` | `query` and filters |
| `POST /search` | `query` and filters. Finds which documents cover something |
| `POST /summaries` | `document_id` |
| `POST /comparisons` | `document_ids` (exactly two), `focus` |
| `POST /extractions` | `document_id`, `query` |
| `POST /contract-reviews` | `document_id` |
| `POST /retrieval/diagnose` | `query`, filters, `mode`, `top_k`. Shows each search stage's score and time, without an AI model |

## Filters

| Field | Meaning |
|---|---|
| `document_ids` | Up to 100 documents. Empty means all of yours |
| `file_types` | Any of `pdf`, `docx`, `image`, `text` |
| `uploaded_after` | This moment or later, such as `2026-01-31T00:00:00Z` |
| `uploaded_before` | Earlier than this moment |

All filters must match. If nothing matches, the reply is 404 rather than a search of everything.

## Errors

Every error has the same shape. The `request_id` is also in the logs.

```json
{"error": {"code": "not_found", "message": "This document was not found.", "request_id": "…"}}
```

| Status | Meaning |
|---|---|
| 401 | No valid login |
| 404 | It does not exist, or belongs to someone else. The two are not told apart on purpose |
| 409 | An account with this email already exists |
| 413 | The file or request is too large |
| 422 | The request is not valid |
| 429 | Too many requests. By default 120 a minute, 20 for AI requests and 10 for logins |
| 502, 503 | An AI model or the database failed |

## Operations

`GET /health/live`, `GET /health/ready` and `GET /metrics` are outside `/api/v1` and need no login. See [deployment](DEPLOYMENT.md) for what must be blocked from the internet.
