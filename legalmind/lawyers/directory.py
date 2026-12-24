"""The lawyers people can look through, and the requests they send."""

import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any, Literal

from legalmind.db import Db
from legalmind.errors import ConflictError, NotFoundError
from legalmind.lawyers.data import AREAS, CITIES, load
from legalmind.lawyers.history import CASES_FILE, REVIEWS_FILE, read

Hiring = Literal["client", "firm"]
OPEN_TO = {"client": "taking_clients", "firm": "open_to_law_firm_jobs"}
MAX_REQUESTS = 50


class Directory:
    def __init__(self, db: Db, show_fees_and_ratings: bool = True):
        self._db = db
        self._open = show_fees_and_ratings
        self.rows = load()
        self.by_id = {row["id"]: row for row in self.rows}
        self.cases: dict[str, list[dict[str, Any]]] = {row["id"]: [] for row in self.rows}
        for case in sorted(read(CASES_FILE), key=lambda row: row["year"], reverse=True):
            kept = {k: v for k, v in case.items() if k not in ("lawyer_id", "fictional")}
            self.cases[case["lawyer_id"]].append({**kept, "year": int(case["year"])})
        self.reviews: dict[str, list[dict[str, Any]]] = {row["id"]: [] for row in self.rows}
        for review in read(REVIEWS_FILE):
            self.reviews[review["lawyer_id"]].append(
                {"stars": int(review["stars"]), "text": review["text"], "year": int(review["year"])}
            )

    def card(self, lawyer_id: str, reasons: list[str] | None = None) -> dict[str, Any]:
        row = self.by_id.get(lawyer_id)
        if row is None:
            raise NotFoundError("This lawyer was not found.")
        cases = self.cases[lawyer_id]
        return {
            "id": row["id"],
            "name": row["name"],
            "enrolment_number": row["enrolment_number"],
            "city": row["city"],
            "state": row["state"],
            "areas": [row["main_area"], *filter(None, row["other_areas"].split(";"))],
            "years_experience": int(row["years_experience"]),
            "languages": row["languages"].split(";"),
            "online": row["online_consultation"] == "True",
            "free_legal_aid": row["free_legal_aid_cases"] == "True",
            "taking_clients": row["taking_clients"] == "True",
            "open_to_law_firms": row["open_to_law_firm_jobs"] == "True",
            "fee": int(row["consultation_fee_inr"]) if self._open else None,
            "rating": float(row["test_rating"]) if self._open else None,
            "review_count": int(row["test_review_count"]) if self._open else None,
            "case_count": len(cases),
            "outcomes": dict(Counter(case["outcome"] for case in cases)),
            "reasons": reasons or [],
        }

    def profile(self, lawyer_id: str) -> dict[str, Any]:
        card = self.card(lawyer_id)
        reviews = self.reviews[lawyer_id] if self._open else []
        return {**card, "cases": self.cases[lawyer_id], "reviews": reviews}

    def search(
        self,
        *,
        text: str = "",
        area: str = "",
        city: str = "",
        language: str = "",
        max_fee: int = 0,
        hiring: Hiring = "client",
        offset: int = 0,
        limit: int = 20,
    ) -> dict[str, Any]:
        words = text.lower().split()
        found = []
        for row in self.rows:
            areas = [row["main_area"], *row["other_areas"].split(";")]
            if (
                row[OPEN_TO[hiring]] != "True"
                or (area and area not in areas)
                or (city and row["city"] != city)
                or (language and language not in row["languages"].split(";"))
                or (max_fee and self._open and int(row["consultation_fee_inr"]) > max_fee)
                or not all(word in f"{row['name']} {row['id']}".lower() for word in words)
            ):
                continue
            order = (bool(area) and row["main_area"] != area, -int(row["years_experience"]))
            found.append((order, row["id"]))
        found.sort()
        shown = [self.card(lawyer_id) for _, lawyer_id in found[offset : offset + limit]]
        return {"total": len(found), "lawyers": shown}

    def options(self) -> dict[str, list[str]]:
        languages = sorted({lang for row in self.rows for lang in row["languages"].split(";")})
        cities = sorted(city for city, _, _ in CITIES)
        return {"areas": list(AREAS), "cities": cities, "languages": languages}

    # Requests. Everyone sees only their own.

    def send_request(
        self, user_id: str, lawyer_id: str, hiring: Hiring, about: str
    ) -> dict[str, Any]:
        card = self.card(lawyer_id)
        if not card["taking_clients" if hiring == "client" else "open_to_law_firms"]:
            raise ConflictError("This lawyer is not available for this at the moment.")
        owned = {"user_id": user_id}
        if self._db.lawyer_requests.find_one({**owned, "lawyer_id": lawyer_id, "hiring": hiring}):
            raise ConflictError("You already have a request for this lawyer. See My requests.")
        if self._db.lawyer_requests.count_documents(owned) >= MAX_REQUESTS:
            raise ConflictError(f"You can have {MAX_REQUESTS} requests. Withdraw one first.")
        row = {
            "_id": uuid.uuid4().hex,
            **owned,
            "lawyer_id": lawyer_id,
            "hiring": hiring,
            "about": about,
            "created_at": datetime.now(UTC),
        }
        self._db.lawyer_requests.insert_one(row)
        return self._request(row)

    def requests(self, user_id: str) -> list[dict[str, Any]]:
        rows = self._db.lawyer_requests.find({"user_id": user_id}).sort("created_at", -1)
        return [self._request(row) for row in rows if row["lawyer_id"] in self.by_id]

    def withdraw(self, user_id: str, request_id: str) -> None:
        done = self._db.lawyer_requests.delete_one({"_id": request_id, "user_id": user_id})
        if not done.deleted_count:
            raise NotFoundError("This request was not found.")

    def _request(self, row: dict[str, Any]) -> dict[str, Any]:
        lawyer = self.by_id[row["lawyer_id"]]
        return {
            "id": row["_id"],
            "lawyer_id": row["lawyer_id"],
            "lawyer_name": lawyer["name"],
            "city": lawyer["city"],
            "hiring": row["hiring"],
            "about": row["about"],
            "created_at": row["created_at"],
        }
