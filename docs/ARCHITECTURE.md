# Architecture

## Packages

| Package | Job |
|---|---|
| `legalmind/api` | Routes, request checks, rate limits, error replies |
| `legalmind/accounts.py` | Registration, login, sessions |
| `legalmind/library.py` | Uploads, processing, listing, deletion |
| `legalmind/ingestion` | Type detection, extraction, OCR, chunking |
| `legalmind/retrieval` | Dense and BM25 search, fusion, reranking |
| `legalmind/agent` | Plan, tools, approval, citations |
| `legalmind/chat.py` | Conversations and history |
| `legalmind/llm` | Model gateway and providers |
| `legalmind/law/` | Short summaries of Indian law with their sources, and the search over them |
| `legalmind/lawyers/` | The lawyer assistant, the list and hiring requests. The data is made up |
| `legalmind/speech.py` | Voice questions and reading answers aloud, optional |
| `legalmind/vision.py` | Photo descriptions, optional |
| `legalmind/websearch.py` | Web search, optional |
| `legalmind/services.py` | Builds everything once and connects it |
| `legalmind/mail.py` | Password reset emails, optional |
| `legalmind/api/web.py` | Serves the built web app |
| `web` | The web app: React, TypeScript, Tailwind. It only calls the API |
| `evaluation` | Retrieval and answer benchmarks |
| `finetuning` | Separate experiment, not used by the application |

Services receive what they need when they are built. Tests use this to replace the AI provider, database and models, and run the rest unchanged.

## Agent

```mermaid
flowchart TD
    S([Question]) --> P[plan<br/>typed list of steps]
    P --> V{validate}
    V -->|invalid, first time| P
    V -->|invalid again| A
    V -->|deletes something| H[approve<br/>paused and stored]
    V -->|safe| X[execute one step]
    H -->|yes| X
    H -->|no| A
    X -->|more steps| X
    X -->|done| A[answer]
    A --> C[cite<br/>check every marker]
    C --> E([Reply])
```

The model decides **which** tools run. Code decides **how**: at most 5 steps, known tools only, documents the user owns only, and one corrected plan at most. A free-running tool loop was rejected because its cost cannot be predicted under tight rate limits.

- A step can use documents that an earlier step found. A failed step does not stop steps that do not need it, and the reply says what is missing.
- The planner sees file names and the conversation, never the documents themselves, so text hidden in a contract cannot choose tools.
- Paused runs are stored in MongoDB and removed when they finish.

## Retrieval

```mermaid
flowchart LR
    Q[Question] --> D[Dense] & B[BM25]
    D & B --> R[Reciprocal Rank Fusion]
    R --> X[Cross-encoder rerank]
    X --> P[Widen to the full section]
```

Documents are cut at legal headings into sections of up to 2400 characters, then into chunks of up to 800. Chunks are searched, sections are read. A search needs a `SearchScope`, which cannot be created without a user.

If one search stage fails, the others still answer and the reply says so. Results are in the [evaluation report](EVALUATION_REPORT.md).

## Model gateway

| Failure | Retry | Next model |
|---|---|---|
| Timeout, lost connection, server error | yes, with growing waits | yes |
| Rate limit | yes, if the wait is short | yes |
| Model retired or unknown | no | yes |
| Rejected key, request too large | no | no |
| Reply in the wrong format | asked once more | no |
| Poor answer | no | **never** |

While an answer is streaming, the model is never switched after the first word.

## Security

- Passwords are hashed with Argon2. Refresh tokens are stored as hashes and replaced on every use. Using an old one ends the session.
- Logging out takes effect at once, because each request checks the session.
- Someone else's document returns "not found", so its existence is not revealed.
- Files are checked by content, limited in size and pages, and stored under generated names.
- Document text is marked as untrusted in prompts. Images in answers are removed, because they could carry data to another server.
- Logs hold IDs and counts, never questions, answers or document text.

## Decisions

| Decision | Why |
|---|---|
| ONNX models through FastEmbed, not PyTorch | The same MiniLM and cross-encoder models with a much smaller install, which suits a computer with 8 GB of memory |
| One provider class for all AI services | Groq, Gemini, OpenAI and Ollama share one API format, so they differ only in address and key |
| MongoDB for everything | One system holds accounts, documents, vectors, keyword search and paused runs |
| Fusion in Python | It works on every MongoDB version and shows each stage's score |
| Rate limits in memory, no Redis | Enough for one API process. Several processes would each count separately, and that is when Redis becomes useful |
| React app served by the API | Streamlit, used at first, could not give real addresses for pages, a source panel beside the answer, or a login that survives a reload. Serving the files from the API needs no second program and no access for other origins |
| Refresh token in an `HttpOnly`, `SameSite=Strict` cookie for browsers | A script cannot read it and another site cannot send it. The access token is kept in memory only. Other programs still use the token routes |
| The browser's token is not replaced on each use | Two open tabs share one cookie, and replacing it in one would look like theft in the other. Logging out or changing the password ends the session at once |
| Role adds one instruction to the answer prompt | The sources and checks stay the same, and without a role the prompt is exactly the measured one |

## Known limits

- Processing runs inside the API process. A restart interrupts it, and the document is then marked as failed after 30 minutes.
- Behind a proxy, login limits see the proxy's address unless the server is told to trust forwarded headers.
- Atlas needs about 10 seconds to index a new document. It is marked as ready once both indexes show all of it, or after 60 seconds.
