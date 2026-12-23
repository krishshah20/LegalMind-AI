# Interview guide

Everything here matches the code. Say plainly what has not been measured yet: speed on MongoDB Atlas, and many users at once.

## The project in one minute

> LegalMind AI answers questions about legal documents and shows the page behind each answer. You upload contracts, including scans. It searches them by meaning and by keyword together, reranks the results, and an agent decides which tools a request needs: a question, a summary, a comparison or a risk review. The part I care about most is trust. Citations are checked in code, extracted facts are dropped if their quote is not in the document, and deleting anything needs the user's approval. I measured the search on real contracts labelled by lawyers.

## Numbers you can defend

From the [evaluation report](EVALUATION_REPORT.md): 270 questions on 25 real contracts.

- With reranking, the top 5 results held **73%** of the marked answers, against **59%** for the original dense search. The 95% interval for the gain is +7 to +20 points.
- Reranking takes about half a second on a laptop CPU. Without it, search takes about 30 ms.
- Fusion alone gave a small gain that this test **cannot confirm**, because its interval includes zero. Saying this in an interview is a strength.

## A request, step by step

1. The API checks the login token and rate limit.
2. The planner model gets the question, recent conversation and file **names**. It returns a typed plan.
3. Code checks the plan: known tools, the user's own documents, at most 5 steps. A bad plan gets one correction.
4. Each step runs. Search steps run dense and BM25 search, merge them with RRF, rerank, and widen each hit to its section.
5. The model writes the answer from numbered sources, streamed to the screen.
6. Code removes citations that point nowhere, and saves the conversation.

## Likely questions

**Why both vector search and BM25?**
Vectors find similar meaning, such as "end the contract" and "termination". BM25 finds exact terms, such as "clause 12.3" or a party's name. In my test each found answers the other missed.

**Why Reciprocal Rank Fusion?**
Cosine and BM25 scores are on different scales. RRF uses only positions, so nothing needs calibrating. In my test a weighted mix did about as well.

**What does a cross-encoder do differently?**
The embedding model reads the question and text separately, so vectors can be prepared in advance. The cross-encoder reads both together, which is more precise and too slow for every chunk. So I use it only on the best 30.

**Why small chunks and large sections?**
Small chunks match precisely. A clause often needs the text around it, so the model reads the full section.

**How do you reduce hallucination?**
Answers use only the sources given. Markers are checked, quotes are compared with the document, and an empty search returns "not found" without calling the model. A cited sentence can still misread its source, which is why answers need their own evaluation.

**Why plan first and not let the model loop over tools?**
A loop can spend an unpredictable number of tokens, and free AI plans have tight limits. A plan can be checked, limited and shown before it runs.

**How does the browser stay logged in safely?**
The long-lived token is in an `HttpOnly`, `SameSite=Strict` cookie, so page scripts cannot read it and other sites cannot send it. The page holds a 15-minute token in memory. A content policy allows scripts from this address only.

**How does a role change the answers?**
It adds one instruction on how to write, such as explaining terms for a student. Search, sources and citation checks do not change.

**What leaves the system during a web search?**
Only the search words from the plan, and only when the user turned it on. Document text is never passed to that tool. The planner is told to keep private details out, but a model can ignore an instruction, so the exact words are shown under the answer.

**What about prompt injection inside a contract?**
The planner sees file names and the conversation, not the documents, so text in a contract cannot directly choose tools. An earlier answer could still quote it. Source text is marked as untrusted. Deletion needs a click. Images in answers are removed, because an image address can leak data.

**How is one user's data kept from another?**
Every search needs a scope that includes the user from the login token. Someone else's document returns "not found". Tests try 14 routes as a second user, and each one refuses.

**What happens when the AI provider fails?**
Short failures are retried with growing waits. Then the next model is used, and the reply names it. It never switches because an answer looks poor, since that would hide a quality problem.

**How do you test something that uses an LLM?**
A local HTTP server imitates the provider, so the real client, retries and streaming are tested without cost. Separate live tests use the real services, and I report them separately.

**What would you change for thousands of users?**
Move document processing to a job queue, share rate limits through Redis, store files in object storage, and run the reranker as its own service.

## Problems worth telling

| Problem | What I learned |
|---|---|
| A model download hung for seven minutes with no error | Compared it with plain HTTPS, which took four seconds, and turned the new protocol off |
| The page showed a stray "None" although every test passed | Automated tests check what you thought of. Looking at the real page finds the rest |
| Wider sections made my pipeline look better than it was | Added a baseline with the same amount of text, so the comparison is fair |
| On real Atlas, a document said "ready" about 12 seconds before search could find it | The indexes update after the write. Processing now waits until both indexes show every section |
| With the real model, correct answers sometimes had no citations | The model wrote 【S1】 instead of [S1]. My stand-in AI could never have shown that, so tests on the real services matter |
| The planner once said "30 days" where the lease says 60, without searching | A prompt rule is not a guarantee. Code now refuses a planning reply that states a fact, and searches instead |
| In a new container, the first question hung on a model download | Everything the app needs at run time belongs in the image. CI now runs the models with the network turned off |
| Half of the database connections failed with a TLS alert | Every node failed at random, and my public address kept changing between two values. Only one was allowed |

## Why is the fine-tuned model not in the application?

I taught Qwen2.5-0.5B to name the type of a contract clause with LoRA, on a 4 GB GPU in 19 minutes. Accuracy went from 44.4% to 87.7% on contracts it had never seen. A TF-IDF classifier with logistic regression reaches 86.6%, and the difference between the two could be chance (p = 0.49). The classifier is far faster and needs no GPU, so for this task I would ship the classifier. Fine-tuning would earn its place on a task that a classifier cannot do, such as writing text in a fixed style.

The first full run failed at 83% with no GPU memory left. I moved from batches of two to one with more accumulation, which keeps the same effective batch, and capped PyTorch's share of the card. Details are in the [report](FINETUNING_REPORT.md).

## For your resume

Use this now:

> Built LegalMind AI, an agentic RAG application for legal documents (Python, FastAPI, LangGraph, MongoDB). Hybrid search with cross-encoder reranking raised Recall@5 from 0.59 to 0.73 on 270 lawyer-labelled questions from 25 real contracts. Includes OCR, verified citations, human approval for deletions, JWT accounts, 160+ automated tests and CI.

Before adding claims about answer quality, run the live tests and `python -m evaluation.answer_benchmark`, and check a sample of the grades by hand.
