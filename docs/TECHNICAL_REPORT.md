# Technical report

LegalMind AI, December 2026. It answers questions about legal documents and shows the page behind each answer. This report says what was built, what was measured, and what was not.

## 1. What existed before

LexRAG, the earlier project, was used as a source of ideas and working parts. It could:

- read text-based PDFs, and refused scans
- answer questions about one document, summarise, compare two, extract facts and search across documents
- search by meaning only, in chunks of 1000 characters
- switch to another Groq model when the first one failed

It had no accounts, so anyone who typed a username saw that user's documents. It had no API and no OCR.

## 2. What improved

| Area | Before | Now |
|---|---|---|
| Access | A typed username | Accounts with Argon2 passwords, short tokens and sessions that can be ended |
| Files | PDF with text | PDF, scans, images, DOCX and TXT |
| Search | Dense only | Dense and BM25, fused and reranked. Recall@5 rose from 0.59 to 0.73 |
| Context | Loose chunks | Whole legal sections, with exact page numbers |
| Agent | A router that picks one path | A checked plan of up to 5 steps, with approval for deletion |
| Citations | A list of pages | A marker on each claim, checked in code |
| AI provider | Groq | Groq, Gemini, OpenAI or a local Ollama, tried in order |
| Use from other programs | None | FastAPI with streaming, rate limits and metrics |

## 3. New features

Risk detection, clause identification, contract review, research from several angles, web search, voice questions, answers read aloud, photo descriptions, filters by type and date, a search inspection page, two benchmarks and a fine-tuning experiment.

## 4. Technologies

| Part | Used |
|---|---|
| Language and API | Python 3.11, FastAPI, Pydantic |
| Agent | LangGraph |
| AI models | gpt-oss-120b and 20b on Groq, Gemini Flash Lite, Whisper |
| Search | MongoDB Atlas Vector Search and Search, FastEmbed with ONNX |
| Reading files | pypdf and RapidOCR among others, see `requirements.txt` |
| Web app | React, TypeScript, Tailwind, tested with Playwright |
| Operations | Docker, Prometheus metrics, GitHub Actions |
| Fine-tuning | Transformers, PEFT, bitsandbytes |

## 5. Architecture

```mermaid
flowchart LR
    U[Web app or another program] -->|JWT| API[FastAPI]
    API --> L[Library<br/>files, OCR, chunks]
    API --> A[Agent<br/>plan, check, run, cite]
    A --> T[11 tools]
    T --> R[Search and rerank]
    T --> G[Model gateway]
    G --> P[AI providers]
    T -.->|only if allowed| W[Web search]
    L -.->|photos with little text| V[Vision model]
    R --> M[(MongoDB)]
    L --> M
```

The improvements that matter most:

- **One place for each rule.** A search cannot be made without a scope that names the user.
- **Plan, check, then run.** Cost has a limit, and text inside a contract cannot choose tools.
- **One gateway for every model.** Retries, fallback, token counts and logs work the same for all providers.
- **Optional parts stay optional.** Without web search, vision or speech, the rest still works.

Details: [architecture](ARCHITECTURE.md), [from file to answer](RAG_PIPELINE.md), [agent](AGENT_WORKFLOW.md), [API](API_DOCUMENTATION.md).

## 6. Tests and measurements

| What | Result |
|---|---|
| Automated tests without credentials | 184 pass. They cover each account's separation, logins and password resets, and failures of the AI and database |
| Web app in a real browser | 12 tests pass: every flow, and every page at four screen sizes in light and dark. The AI is a stand-in |
| Web app in Docker with Groq and Atlas | Account, role, upload, question and source view work (2026-12-24) |
| Live tests on Groq and Atlas | All 6 pass (2026-12-24, with gpt-oss-20b): follow-up questions, missing information, comparison, summary and extraction, search across documents, account separation and approved deletion |
| Docker Compose with Groq and Atlas | Account, scanned file, question, restart and deletion work |
| Search, 270 questions on 25 real contracts | Recall@5 0.725 against 0.589, 95% interval of the gain +0.07 to +0.20. [Report](EVALUATION_REPORT.md) |
| Fine-tuning, 536 unseen clauses | 87.7% against 44.4% for the base model and 86.6% for a simple classifier. [Report](FINETUNING_REPORT.md) |
| Answer quality | Being measured. The free plan allows 100 requests a day, so the run takes more than one day. No number is claimed until it is finished |

Problems that only the real services showed, all fixed:

- Documents were marked ready before Atlas could find them.
- Correct answers lost their citations, because the model used another bracket style.
- On a follow-up question, the smaller model answered from the planning step without searching. It said 30 days where the lease says 60. Code now refuses such a reply and searches.
- In a new container, the first question hung while a search model was downloading. The models are now part of the image, and CI checks that they work without a network.

## 7. Limits

- Answer quality on real contracts is not measured yet.
- The Compose setup was run on one computer with Atlas. Its option with a local MongoDB has not been run.
- It has not been deployed to a cloud, and has not been tested with many users at once. Rate limits are kept in memory, so they work for one API process only.
- Search speed was measured in memory, not on Atlas.
- Web search depends on which pages Groq's tool opens. In one of two live tries it opened the right page but missed the clause. The choice of text was improved afterwards, and still needs another live try. Photo descriptions were tried on a drawing only, and voice with a computer-spoken question only.
- Free AI plans have tight limits, per minute and per day. In December 2026 Groq allowed 100 requests a day on gpt-oss-120b and 200,000 tokens a day on gpt-oss-20b. Long documents can take a minute or more.
- The models work best in English.
- It explains documents. It is not legal advice.

## 8. How to run it

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m legalmind setup
```

Fill in `.env`, then check the connections and start the API:

```powershell
python -m legalmind check
python -m legalmind serve
```

Build the web app once with `npm --prefix web ci` and `npm --prefix web run build`, then open http://localhost:8000. To look around without keys, use `python -m tests.demo_server` in place of `serve`.

## 9. How to deploy it

`docker compose up --build` starts everything on one computer. For a server, follow the [deployment guide](DEPLOYMENT.md): production mode, HTTPS in front, metrics blocked from the internet, a limited database user and backups. No cloud hosting has been set up, because it can cost money.

## 10. What to do next

1. Finish the answer measurement and check a sample by hand.
2. Deploy the containers to one cloud provider.
3. Move document processing to a job queue and rate limits to Redis before serving many users.
