# How the agent works

The agent is a LangGraph graph that plans once, checks the plan in code, then runs it. The model decides **which** tools run. Code decides **how**.

```mermaid
flowchart TD
    S([Question]) --> P[plan<br/>typed list of steps]
    P --> V{validate}
    V -->|invalid, first time| P
    V -->|invalid again| A
    V -->|greeting or clarifying question| A
    V -->|deletes something| H[approve<br/>paused and stored]
    V -->|safe| X[execute one step]
    H -->|yes| X
    H -->|no| A
    X -->|more steps| X
    X -->|done| A[answer]
    A --> C[cite]
    C --> E([Reply])
```

## Tools

| Tool | Reads | Does |
|---|---|---|
| `legal_qa` | Best 5 sections | Finds the text that answers a question |
| `cross_document_search` | Best 30 chunks | Finds which documents cover something, at most two sections each |
| `legal_research` | Four searches | Looks at a question from several angles |
| `web_search` | Up to 2 web pages | Looks up public information. Only if the user allows it |
| `summarise` | Whole document | Summarises in parts, then merges |
| `compare` | Two whole documents | Compares clause by clause |
| `extract` | Whole document | Lists facts with an exact quote |
| `identify_clauses` | Whole document | Names and explains each clause |
| `identify_risks` | Whole document | Lists risky terms by severity |
| `analyse_contract` | Whole document | Key facts, risks and clauses together |
| `delete_document` | | Deletes, after approval |

## An example

"Find my lease and compare it with the NDA" becomes:

```json
{
  "standalone_question": "Compare the lease with the NDA.",
  "reply": "",
  "steps": [
    {"tool": "compare", "query": "Compare all terms.", "documents": ["D1", "D2"], "depends_on": []}
  ]
}
```

The planner sees labels and file names, so it can pick D1 and D2 at once. When a name gives no hint, it can search first and let a later step use the documents that were found, through `depends_on`.

## What the plan check refuses

- More than 5 steps, or a tool that does not exist.
- A document label the user does not have.
- A step that depends on itself or a later step.
- A comparison that does not name two documents.
- A deletion that does not name its documents directly, because the user must see what they approve.
- A web search the user did not allow.
- A reply without steps that states something. The planner has not read the documents, so it may only greet or ask back. If it does this twice, the documents are searched instead.

The planner gets the list of problems and one more try. After that the reply asks the user to name the documents.

## When something fails

| Failure | What happens |
|---|---|
| Model busy or unavailable | The gateway retries, then uses the next model |
| Database connection lost | The step is tried once more |
| One step fails | Steps that do not need it still run, and the reply says what is missing |
| Every step fails | The reply is the first error |
| Quote not in the document | The item is dropped, and a note says so |

## Approval

Deleting pauses the graph and stores it in MongoDB. The user sees the file names and chooses. An approval works once, only for that user, and expires after 30 minutes. The model has no way to approve.

## Web search

Off by default, and allowed for one question at a time with `web: true` or the switch in the chat.

- The search tool receives only the query from the plan, never document text. The planner has seen the question, the recent conversation and file names, so it is told to leave out names, amounts and other private details. That is an instruction to a model, not a guarantee. The exact words that were sent are shown under the answer.
- Groq's browser tool runs the search. Only pages it really opened become sources, and each citation links to its page.
- A long page is cut into parts, and six are read. They are chosen in turns by shared words and by the reranker. In a check on 40 questions about long contracts, this held the marked answer in 36 cases, against 28 for three parts chosen by shared words. That check used contracts, not web pages.
- Web text is marked as untrusted, like document text, and cannot choose tools because the plan is already made.
- Web pages can be wrong or out of date, and the tool may not open the best one.

`WEB_SEARCH_ROUTE=` empty removes the tool.

## Limits against runaway cost

At most 5 steps, 2 plans, and 12 batches of about 4000 tokens for each whole-document reading. A document that is longer is read up to a page, and the reply says which.

## Privacy

Paused runs hold document text, so they are removed as soon as they finish or expire. Logs hold tool names, counts and times, never questions, answers or document text.
