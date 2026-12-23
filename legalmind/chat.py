"""Conversations: history, answering, and pausing for approval."""

import logging
import uuid
from datetime import timedelta
from typing import Any

from legalmind.agent import prompts
from legalmind.agent.graph import AgentState, Emit, LegalAgent
from legalmind.agent.tools import ask
from legalmind.config import Settings
from legalmind.db import Db, as_utc, now
from legalmind.errors import LLMError, NotFoundError
from legalmind.languages import Language
from legalmind.llm.base import Message
from legalmind.llm.gateway import LLMGateway, record_calls, total_usage

logger = logging.getLogger(__name__)

# Long answers are shortened in the prompt. The stored conversation is always complete.
HISTORY_CHARACTERS = 1200


class Chat:
    def __init__(self, db: Db, agent: LegalAgent, llm: LLMGateway, settings: Settings):
        self._db = db
        self._agent = agent
        self._llm = llm
        self._settings = settings

    # Conversations

    def list_all(self, user_id: str) -> list[dict[str, Any]]:
        return list(
            self._db.conversations.find({"user_id": user_id}).sort("updated_at", -1).limit(100)
        )

    def get(self, user_id: str, conversation_id: str) -> dict[str, Any]:
        row = self._db.conversations.find_one({"_id": conversation_id, "user_id": user_id})
        if row is None:
            raise NotFoundError("This conversation was not found.")
        return row

    def messages(self, user_id: str, conversation_id: str) -> list[dict[str, Any]]:
        self.get(user_id, conversation_id)
        query = {"conversation_id": conversation_id, "user_id": user_id}
        rows = sorted(self._db.messages.find(query), key=lambda row: row["position"])
        waiting = self._db.approvals.find_one(query)
        if rows and waiting and as_utc(waiting["expires_at"]) > now():
            rows[-1]["approval_id"] = waiting["_id"]  # so a reopened page can still answer it
        return rows

    def delete(self, user_id: str, conversation_id: str) -> None:
        self.get(user_id, conversation_id)
        owned = {"conversation_id": conversation_id, "user_id": user_id}
        for approval in self._db.approvals.find(owned):
            self._agent.discard(approval["_id"])
        self._db.approvals.delete_many(owned)
        self._db.messages.delete_many(owned)
        self._db.conversations.delete_one({"_id": conversation_id, "user_id": user_id})

    # Answering

    def ask(
        self,
        user_id: str,
        question: str,
        conversation_id: str | None,
        document_ids: list[str],
        emit: Emit = lambda event: None,
        web: bool = False,
        style: str = "",
        language: Language = "en",
    ) -> dict[str, Any]:
        history = self._history(user_id, conversation_id) if conversation_id else []
        run_id = uuid.uuid4().hex
        with record_calls() as calls:
            state, pending = self._agent.start(
                run_id, user_id, question, history, document_ids, emit, web, style, language
            )
        if conversation_id is None:
            conversation_id = uuid.uuid4().hex
            self._db.conversations.insert_one(
                {
                    "_id": conversation_id,
                    "user_id": user_id,
                    "title": question[:80],
                    "summary": "",
                    "summarised": 0,
                    "created_at": now(),
                    "updated_at": now(),
                }
            )
        self._save(user_id, conversation_id, "user", {"content": question})
        if pending:
            self._db.approvals.insert_one(
                {
                    "_id": run_id,
                    "user_id": user_id,
                    "conversation_id": conversation_id,
                    "expires_at": now() + timedelta(minutes=self._settings.approval_minutes),
                }
            )
        return self._finish(user_id, conversation_id, run_id, state, pending, calls)

    def decide(
        self, user_id: str, run_id: str, approved: bool, emit: Emit = lambda event: None
    ) -> dict[str, Any]:
        # Taken out of the database first, so one approval can never run twice.
        approval = self._db.approvals.find_one_and_delete({"_id": run_id, "user_id": user_id})
        if approval is None or as_utc(approval["expires_at"]) <= now():
            if approval:
                self._agent.discard(run_id)
            raise NotFoundError("This approval was already used or has expired.")
        with record_calls() as calls:
            state, pending = self._agent.resume(run_id, approved, emit)
        return self._finish(user_id, approval["conversation_id"], run_id, state, pending, calls)

    # Internals

    def _finish(
        self,
        user_id: str,
        conversation_id: str,
        run_id: str,
        state: AgentState,
        pending: str | None,
        calls: list[Any],
    ) -> dict[str, Any]:
        usage = total_usage(calls)
        message = {
            "content": pending or state["answer"],
            "citations": [] if pending else state["citations"],
            "notes": [] if pending else state["notes"],
            "tools": [step["tool"] for step in state["plan"]["steps"]],
            "model": calls[-1].model if calls else None,
            "used_fallback": any(call.used_fallback for call in calls),
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
        }
        self._save(user_id, conversation_id, "assistant", message)
        return {
            "conversation_id": conversation_id,
            "approval_id": run_id if pending else None,
            **message,
        }

    def _save(self, user_id: str, conversation_id: str, role: str, message: dict[str, Any]) -> None:
        position = self._db.messages.count_documents({"conversation_id": conversation_id})
        self._db.messages.insert_one(
            {
                "_id": uuid.uuid4().hex,
                "conversation_id": conversation_id,
                "user_id": user_id,
                "position": position,
                "role": role,
                "created_at": now(),
                **message,
            }
        )
        self._db.conversations.update_one({"_id": conversation_id}, {"$set": {"updated_at": now()}})

    def _history(self, user_id: str, conversation_id: str) -> list[Message]:
        """Recent messages, after a summary of anything older."""
        conversation = self.get(user_id, conversation_id)
        messages = self.messages(user_id, conversation_id)
        keep = self._settings.history_messages
        summary, covered = conversation["summary"], conversation["summarised"]
        if len(messages) - covered > keep * 2:
            try:
                older = messages[covered:-keep]
                summary = self._compress(summary, older)
                covered += len(older)
                self._db.conversations.update_one(
                    {"_id": conversation_id},
                    {"$set": {"summary": summary, "summarised": covered}},
                )
            except LLMError:
                logger.warning("History could not be compressed, using recent messages")
        recent = messages[max(covered, len(messages) - keep) :]
        history: list[Message] = []
        if summary:
            history.append({"role": "user", "content": f"Earlier conversation: {summary}"})
        for message in recent:
            history.append(
                {"role": message["role"], "content": message["content"][:HISTORY_CHARACTERS]}
            )
        return history

    def _compress(self, summary: str, messages: list[dict[str, Any]]) -> str:
        lines = [f"{m['role']}: {m['content'][:HISTORY_CHARACTERS]}" for m in messages]
        text = "\n".join([f"Earlier summary: {summary}" if summary else "", *lines]).strip()
        return self._llm.complete(ask(prompts.COMPRESS, text)).text
