"""Compares retrieval pipelines on real contracts.

    python -m evaluation.retrieval_benchmark --contracts 15

Writes raw results to evaluation/runs/ and the report to docs/EVALUATION_REPORT.md.
No AI provider or database account is used.
"""

import argparse
import json
import platform
import time
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean, median
from typing import Any

import mongomock

from evaluation.dataset import Contract, load
from evaluation.metrics import difference_interval, ndcg, precision, recall, reciprocal_rank
from legalmind.config import Settings
from legalmind.ingestion.chunking import Child, Parent, build_chunks, split_span
from legalmind.ingestion.extract import Page
from legalmind.ingestion.ocr import OcrEngine
from legalmind.library import Library
from legalmind.retrieval.local_models import CrossEncoderReranker, FastEmbedder
from legalmind.retrieval.models import SearchScope
from legalmind.retrieval.pipeline import RetrievalPipeline
from legalmind.retrieval.retrievers import LocalBM25, LocalDense

K = 5
USER = "benchmark"
PIPELINES = {
    "Baseline: 1000-character chunks, dense": ("baseline", "dense", K),
    # Sends about as much text as the pipelines below, so context recall can be compared fairly.
    "Baseline, 12 chunks as context": ("baseline", "dense", 12),
    "Dense": ("sections", "dense", K),
    "BM25": ("sections", "bm25", K),
    "Hybrid, weighted": ("sections", "hybrid_weighted", K),
    "Hybrid, RRF": ("sections", "hybrid_rrf", K),
    "Hybrid, RRF, reranked": ("sections", "hybrid_rrf_rerank", K),
}
METRICS = ("recall", "precision", "mrr", "ndcg", "context_recall")


def covers(start: int, end: int, span: tuple[int, int]) -> bool:
    """The piece holds at least half of the answer, or lies mostly inside a longer answer."""
    overlap = min(end, span[1]) - max(start, span[0])
    return overlap > 0 and overlap * 2 >= min(span[1] - span[0], end - start)


class Corpus:
    """Contracts stored with one chunking method, in an in-memory database."""

    def __init__(self, contracts: list[Contract], baseline: bool, embedder: Any, reranker: Any):
        settings = Settings(_env_file=None, search_backend="local")
        db = mongomock.MongoClient()["benchmark"]
        library = Library(db, embedder, OcrEngine(), settings)
        started = time.perf_counter()
        self.places: dict[str, tuple[int, int]] = {}
        for contract in contracts:
            if baseline:
                # The original LexRAG settings. Each chunk is its own section.
                spans = split_span(contract.text, 0, len(contract.text), 1000, 150)
                pieces = [contract.text[a:b] for a, b in spans]
                parents = [Parent(text, 1, 1, [Child(text, 1, 1)]) for text in pieces]
            else:
                parents = build_chunks(
                    [Page(1, contract.text)],
                    settings.parent_size,
                    settings.child_size,
                    settings.child_overlap,
                )
            document = {"_id": contract.name, "user_id": USER, "filename": contract.name}
            library._store(document, parents)
            for name in ("chunks", "parents"):
                position = 0
                for row in db[name].find({"document_id": contract.name}):
                    position = contract.text.index(row["text"], position)
                    self.places[row["_id"]] = (position, position + len(row["text"]))
                    position += 1
        self.seconds = time.perf_counter() - started
        self.chunks: dict[str, list[str]] = {}
        for row in db.chunks.find():
            self.chunks.setdefault(row["document_id"], []).append(row["_id"])
        self.pipeline = RetrievalPipeline(
            db, LocalDense(db, embedder), LocalBM25(db), reranker, settings
        )

    def found(self, key: str, spans: list[tuple[int, int]]) -> set[int]:
        return {n for n, span in enumerate(spans) if covers(*self.places[key], span)}


def run(contracts: list[Contract]) -> dict[str, Any]:
    settings = Settings(_env_file=None)
    embedder = FastEmbedder(settings.embedding_model, settings.model_dir)
    reranker = CrossEncoderReranker(settings.reranker_model, settings.model_dir)
    embedder.embed(["warm up"])  # loading time is not search time
    reranker.score("warm up", ["warm up"])
    corpora = {
        "baseline": Corpus(contracts, True, embedder, reranker),
        "sections": Corpus(contracts, False, embedder, reranker),
    }
    rows = []
    for label, (corpus_name, mode, context_size) in PIPELINES.items():
        corpus = corpora[corpus_name]
        for contract in contracts:
            scope = SearchScope(USER, (contract.name,))
            for question in contract.questions:
                spans = question.spans
                started = time.perf_counter()
                result = corpus.pipeline.retrieve(question.text, scope, context_size, mode)  # type: ignore[arg-type]
                seconds = time.perf_counter() - started
                hits = [corpus.found(chunk.chunk_id, spans) for chunk in result.chunks]
                context = [corpus.found(p.parent_id, spans) for p in result.passages]
                relevant = sum(bool(corpus.found(c, spans)) for c in corpus.chunks[contract.name])
                rows.append(
                    {
                        "pipeline": label,
                        "contract": contract.name,
                        "topic": question.topic,
                        "recall": recall(hits, K, len(spans)),
                        "precision": precision(hits, K),
                        "mrr": reciprocal_rank(hits),
                        "ndcg": ndcg(hits, K, relevant),
                        "context_recall": recall(context, context_size, len(spans)),
                        "context_characters": sum(len(p.text) for p in result.passages),
                        "seconds": seconds,
                        "skipped": result.diagnostics.skipped,
                    }
                )
    return {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "machine": f"{platform.system()} {platform.machine()}, CPU only",
        "embedding_model": settings.embedding_model,
        "reranker_model": settings.reranker_model,
        "contracts": len(contracts),
        "questions": sum(len(contract.questions) for contract in contracts),
        "indexing": {
            name: {"seconds": corpus.seconds, "chunks": sum(map(len, corpus.chunks.values()))}
            for name, corpus in corpora.items()
        },
        "rows": rows,
    }


def report(results: dict[str, Any]) -> str:
    groups = {label: [r for r in results["rows"] if r["pipeline"] == label] for label in PIPELINES}
    base = next(iter(groups.values()))
    contracts = [row["contract"] for row in base]
    lines = [
        "# Evaluation report",
        "",
        "Generated by `python -m evaluation.retrieval_benchmark`. Do not edit by hand.",
        "",
        "## Retrieval",
        "",
        f"Run on {results['date'][:10]}: {results['questions']} questions about "
        f"{results['contracts']} real contracts from the test set of "
        "[CUAD](https://www.atticusprojectai.org/cuad) (CC BY 4.0), in which lawyers marked the "
        "answers. Each question is asked about its own contract.",
        "",
        f"| Pipeline | Recall@{K} | Precision@{K} | MRR | NDCG@{K} | Context recall "
        "| Context characters | Median search time |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for label, rows in groups.items():
        values = " | ".join(f"{mean(row[m] for row in rows):.3f}" for m in METRICS)
        characters = mean(row["context_characters"] for row in rows)
        lines.append(
            f"| {label} | {values} | {characters:,.0f} "
            f"| {median(row['seconds'] for row in rows) * 1000:.0f} ms |"
        )
    lines += [
        "",
        "### Difference from the baseline",
        "",
        "Mean difference with a 95% bootstrap interval over contracts. "
        "If the interval includes 0, this run does not show a difference.",
        "",
        f"| Pipeline | Recall@{K} | MRR | Context recall |",
        "|---|---|---|---|",
    ]
    for label, rows in list(groups.items())[1:]:
        cells = []
        for metric in ("recall", "mrr", "context_recall"):
            ours, theirs = [r[metric] for r in rows], [r[metric] for r in base]
            low, high = difference_interval(ours, theirs, contracts)
            cells.append(f"{mean(ours) - mean(theirs):+.3f} ({low:+.3f} to {high:+.3f})")
        lines.append(f"| {label} | {' | '.join(cells)} |")
    old, new = results["indexing"]["baseline"], results["indexing"]["sections"]
    skipped = sum(bool(row["skipped"]) for row in results["rows"])
    lines += [
        "",
        "### How to read this",
        "",
        "- **Recall** counts marked answers found by the top chunks. **Context recall** counts "
        "those present in the text sent to the model, after each chunk is widened to its section.",
        "- The baseline uses the original LexRAG settings: 1000-character chunks with 150 overlap. "
        "The others use 800-character chunks inside sections of up to 2400 characters. Wider "
        "sections send more text to the model, so the second row shows the baseline with a similar "
        "amount of text.",
        "- A chunk counts as a match when it holds at least half of a marked answer.",
        f"- Embedding took {old['seconds']:.0f} s for {old['chunks']} baseline chunks and "
        f"{new['seconds']:.0f} s for {new['chunks']} section chunks.",
        f"- Search stages that failed and were skipped: {skipped}.",
        f"- Models: `{results['embedding_model']}` and `{results['reranker_model']}`. "
        f"Machine: {results['machine']}. Search ran in memory, not on MongoDB Atlas, so "
        "times there will differ.",
        "",
        "### Limits",
        "",
        "- Contracts above 60,000 characters are left out, and all are in English, mostly from "
        "US company filings.",
        "- Only questions that have an answer are used, so this does not measure how well the "
        "app says that something is missing.",
        "- Questions name the clause type, which helps keyword search.",
        "",
        "## Answers",
        "",
        "Correctness, faithfulness, citations and invented answers are measured separately, "
        "because they need an AI provider. See `docs/ANSWER_REPORT.md`. If that file does not "
        "exist, they have **not been run**.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--contracts", type=int, default=15)
    contracts = load(parser.parse_args().contracts)
    results = run(contracts)
    folder = Path("evaluation/runs")
    folder.mkdir(parents=True, exist_ok=True)
    name = results["date"].replace(":", "")[:17]
    (folder / f"retrieval-{name}.json").write_text(json.dumps(results, indent=1), "utf-8")
    text = report(results)
    Path("docs/EVALUATION_REPORT.md").write_text(text, "utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
