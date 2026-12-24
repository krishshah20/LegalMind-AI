# LegalMind AI

An agent that reads legal documents, compares contracts and cites the page behind every answer.

> **Status:** working. The main features are tested on Groq and MongoDB Atlas. See [Status](#status) for what is tested and how.

## What it does

- **Reads** PDF, scanned PDF, images, DOCX and TXT. Pages without text go through OCR, and photos with little text can be described by a vision model.
- **Searches** with vectors and BM25 together, merges both with Reciprocal Rank Fusion, then reranks with a cross-encoder.
- **Plans** each request with LangGraph: questions, research, summaries, comparisons, extraction, clauses, risks and full contract reviews, chained when needed. A chat can also search the web, if you turn it on.
- **Listens and speaks** English, Hindi and Gujarati, in text and in voice.
- **Explains Indian law.** Questions about offences, bail, FIR, cheque bounce, rent, consumer rights and more are answered from 76 short summaries, each linked to its source. They are not the official text and no lawyer has reviewed them.
- **Finds lawyers.** A second assistant matches a problem with lawyers and answers questions about their practice and past cases. All 200 lawyers, their cases and their reviews are made up, so no request reaches anyone.
- **Checks itself.** Citations that point nowhere are removed. Extracted items whose quote is not in the document are dropped.
- **Asks first.** Deleting a document pauses the agent until you approve.
- **Writes for the reader.** A lawyer, a student and a business user get the same facts, written differently. The role is chosen once and kept with the account.
- **Keeps users apart.** Every query is limited to the logged-in user's documents.

```mermaid
flowchart LR
    C[Web app<br/>React, TypeScript, Tailwind] -->|JWT, SSE| API[FastAPI]
    API --> AG[LangGraph agent]
    API --> IN[Ingestion<br/>extract, OCR, chunk, embed]
    AG --> T[Legal tools]
    T --> R[Retrieval<br/>dense + BM25, RRF, rerank]
    AG --> G[Model gateway<br/>retry, fallback, usage]
    T --> G
    G --> P[Groq, Gemini, OpenAI or Ollama]
    R --> M[(MongoDB)]
    IN --> M
```

## Run it

You need Python 3.11, Node 24, a [MongoDB Atlas](https://cloud.mongodb.com) connection string, and a key from [Groq](https://console.groq.com/keys) or [Gemini](https://aistudio.google.com/apikey). In Atlas, allow your public IP address under Network Access. If connections fail now and then with a TLS alert, your provider may switch between several addresses, and each one must be allowed.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m legalmind setup    # creates .env, then fill in MONGODB_URI and a key
python -m legalmind check    # tests both connections
python -m legalmind download # fetches the search models, about 180 MB
npm --prefix web ci          # the web app's packages
npm --prefix web run build
python -m legalmind serve    # http://localhost:8000, the API is described at /docs
```

The web app is served by the API, so there is one address and one program. While changing the web app, `npm --prefix web run dev` shows changes at once.

To look around without any keys, run `python -m tests.demo_server` instead of `serve`, after building the web app. Search and text recognition are real there, but answers are canned and nothing is kept.

Docker is covered in the [deployment guide](docs/DEPLOYMENT.md).

Models are set in one line of `.env`, in the order they are tried:

```
LLM_ROUTES=groq:openai/gpt-oss-120b,groq:openai/gpt-oss-20b,gemini:gemini-flash-lite-latest
```

Providers without a key are skipped. A fallback is used only when a model is unavailable, never because an answer looks poor, and the reply names the model that wrote it.

## Test it

```powershell
python check.py
```

This runs formatting, lint, type checks and all tests that need no credentials. The AI provider is a local HTTP server, MongoDB is `mongomock`, and the embedding, reranking and OCR models are small stand-ins.

`pytest -m browser` opens the built web app in Edge or Chrome and goes through every flow and page at four screen sizes, in light and dark. `pytest -m live` runs the whole journey on your real AI provider and database, and removes its data afterwards. `pytest -m models` tests the real embedding, reranking and OCR models. `python -m evaluation.retrieval_benchmark` compares the search pipelines on real contracts.

## Status

| Part | State |
|---|---|
| Accounts, ingestion, retrieval, agent, API | Built, tested with stand-ins |
| Web app | Every flow and page tested in a real browser, with stand-ins for the AI. The sending of reset emails is tested with a stand-in mail server only |
| Embedding, reranking and OCR models | Tested with the real models |
| Retrieval benchmark | [Measured on real contracts](docs/EVALUATION_REPORT.md) |
| MongoDB Atlas | Tested live: upload, both search indexes and separation between accounts |
| Real AI provider | All 6 live tests pass with Groq and Atlas: questions with follow-ups, missing information, comparison, summary, extraction, search across documents, account separation and approved deletion |
| Answer quality | Benchmark written and tested with a stand-in AI. **Not measured yet**, it needs an AI key: `python -m evaluation.answer_benchmark` |
| Docker | The Compose setup was run with Groq and Atlas: account, scanned file, question, restart and deletion. The `local-db` option is **not tested yet** |
| Voice questions | A computer-spoken question was transcribed correctly by the real service. Not tried with a microphone |
| Web search | Tried live: a legal question was answered with a link to the page. Finding the best page is not measured |
| Photo descriptions | Tried live on a simple drawing, not on real photos |
| Reading answers aloud | The button is built. The sound still needs a check by ear |
| Fine-tuning experiment | Done with LoRA on a 4 GB GPU: 87.7% against 44.4% for the original model, but a simple classifier reaches 86.6%. See the [report](docs/FINETUNING_REPORT.md). The application does not use it |

## Documents

- [Technical report](docs/TECHNICAL_REPORT.md): what was built, measured and left open
- [Architecture and decisions](docs/ARCHITECTURE.md)
- [API](docs/API_DOCUMENTATION.md)
- [From file to answer](docs/RAG_PIPELINE.md)
- [How the agent works](docs/AGENT_WORKFLOW.md)
- [Evaluation report](docs/EVALUATION_REPORT.md)
- [Fine-tuning report](docs/FINETUNING_REPORT.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Interview guide](docs/INTERVIEW_GUIDE.md)

LegalMind explains what documents say. It is not legal advice.
