# From file to answer

How a document becomes searchable, and how a question finds the right text. The agent that decides when to search is described in [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md).

## Adding a document

```mermaid
flowchart TD
    U[Upload] --> T{Type, from the content}
    T -->|PDF| P[Text of each page]
    T -->|DOCX, TXT| W[Text]
    T -->|Image| O[OCR]
    P -->|page has almost no text| O
    O -->|image with little text| V[Photo description<br/>optional]
    P & W & O & V --> S[Sections<br/>up to 2400 characters]
    S --> C[Chunks<br/>up to 800 characters]
    C --> E[Embeddings]
    E --> M[(MongoDB)]
    M --> R[Wait until search can find it<br/>then mark as ready]
```

| Step | What happens | Why |
|---|---|---|
| Type | Read from the file's content | A file name can lie |
| Text | Taken from the PDF. A page with fewer than 20 characters goes through OCR | OCR is slower and less exact, so it runs only where needed |
| Photo description | An image with at most 200 characters of recognised text is also described by a vision model | A photo of damage holds no words to search |
| Sections | Cut at legal headings such as "12.3 Payment" or "ARTICLE IV" | A clause stays whole |
| Chunks | Sections are cut again, with an overlap of 120 characters | Small pieces match precisely |
| Embeddings | `all-MiniLM-L6-v2`, on this computer | No document text leaves for this step |

Every chunk is a slice of the original text, so its page numbers are exact.

### Photo descriptions

The description is stored after a line saying that an AI model wrote it and that it may be wrong. The prompt asks only for what can be seen, without guessing causes or fault.

The image is sent to the service in `VISION_ROUTE`, by default Google Gemini. It is saved again first, which removes hidden data such as the place it was taken. Without a Gemini key, or with `VISION_ROUTE=` empty, no image is sent and OCR works as before. If the service fails, the document is still processed and shows a warning.

## Answering a question

```mermaid
flowchart LR
    Q[Question] --> F[Allowed documents<br/>owner, choice, type, date]
    F --> D[Dense search<br/>best 30]
    F --> B[BM25 search<br/>best 30]
    D & B --> R[Reciprocal Rank Fusion]
    R --> X[Cross-encoder<br/>reranks 30]
    X --> P[Full sections<br/>of the best 5]
    P --> A[Answer with markers]
    A --> K[Marker check in code]
```

1. **Rewriting.** The planner turns "and what about the other one?" into a question that makes sense alone. Research also searches from three more angles.
2. **Filters.** Documents are limited to the owner first, then to chosen documents, file types and upload dates. If nothing matches, the reply says so. It never falls back to searching everything.
3. **Two searches.** Dense search finds similar meaning. BM25 finds exact words and keeps clause numbers such as 12.3 whole.
4. **Fusion.** Each result scores `1 / (60 + position)` in each list. Only positions count, because the two kinds of score cannot be compared.
5. **Reranking.** `ms-marco-MiniLM-L-6-v2` reads the question and chunk together. This gave the largest gain in the [benchmark](EVALUATION_REPORT.md).
6. **Widening.** Each of the best chunks is replaced by its full section, without repeats.
7. **Answer.** The model sees numbered sources and must mark each claim, such as `[S2]`.
8. **Check.** Code removes markers that point nowhere. If no marker is left, a note tells the reader to check the answer.

If one search or the reranker fails, the rest still answers and the reply says which stage was missing.

## Where the search runs

| `SEARCH_BACKEND` | Dense | BM25 |
|---|---|---|
| `atlas` | `$vectorSearch` | `$search` |
| `local` | Cosine similarity in Python | `rank-bm25` in Python |

`local` reads every allowed chunk for each question. It suits tests and small collections.

## Settings to tune

`TOP_K`, `CANDIDATE_COUNT`, `RETRIEVAL_MODE`, `PARENT_SIZE`, `CHILD_SIZE`, `CHILD_OVERLAP` and `RRF_K` can be set in `.env`. New sizes apply only to documents added afterwards. The Search page shows the score of every stage for a query, without using an AI model.

## Known limits

- The embedding and reranking models are trained mostly on English.
- Tables become plain text, so a value can lose its column heading.
- OCR mistakes stay in the text. The number of OCR pages is shown for each document.
- Only the marked pages are certain. A cited sentence can still misread its source.
