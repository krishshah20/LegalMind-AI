"""The lawyer section through the API, with a scripted model."""

import pytest

from legalmind.lawyers.history import CASES_FILE, REVIEWS_FILE, make, read


def reading(**changes):
    base = {"intent": "find", "lawyers": [], "area": "", "city": "", "language": ""}
    return {**base, "max_fee": 0, "in_danger": False, **changes}


def chat(user, message="My landlord keeps my deposit", **body):
    reply = user.post("/lawyers/chat", json={"message": message, **body})
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_files_are_what_the_script_makes_and_marked_as_made_up():
    for file, rows in zip((CASES_FILE, REVIEWS_FILE), make(), strict=True):
        assert [{k: str(v) for k, v in row.items()} for row in rows] == read(file)
        assert all(row["fictional"] for row in rows)


def test_browse_and_filter(alice, client):
    everyone = alice.get("/lawyers").json()
    assert len(everyone["lawyers"]) == 20 < everyone["total"] <= 200
    some = alice.get("/lawyers?city=Pune&area=tenancy&max_fee=5000").json()
    assert some["total"] and all(
        one["city"] == "Pune" and "tenancy" in one["areas"] and one["taking_clients"]
        for one in some["lawyers"]
    )
    firms = alice.get("/lawyers?hiring=firm").json()["lawyers"]
    assert all(one["open_to_law_firms"] for one in firms)
    second = alice.get("/lawyers?offset=20").json()["lawyers"]
    assert not {x["id"] for x in second} & {x["id"] for x in everyone["lawyers"]}
    assert client.get("/api/v1/lawyers").status_code == 401


def test_profile_shows_cases_and_reviews(alice, services):
    profile = alice.get("/lawyers/LAW-001").json()
    assert profile["case_count"] == len(profile["cases"]) == sum(profile["outcomes"].values())
    assert profile["fee"] and profile["reviews"]
    services.lawyers._open = False
    hidden = alice.get("/lawyers/LAW-001").json()
    assert (hidden["fee"], hidden["rating"], hidden["reviews"]) == (None, None, [])
    assert alice.get("/lawyers/LAW-999").status_code == 404


def test_assistant_finds_lawyers(alice, ai):
    ai.replies["Reading"] = reading(area="tenancy", city="Pune")
    reply = chat(alice)
    assert 1 <= len(reply["lawyers"]) <= 5
    assert reply["lawyers"][0]["city"] == "Pune" and reply["lawyers"][0]["reasons"]
    ai.replies["Reading"] = reading(area="domestic_violence", city="Pune", in_danger=True)
    assert "112" in chat(alice)["notice"]
    hindi = chat(alice, "मेरे पति मुझे मारते हैं")
    assert "वकील" in hindi["text"]
    assert "Pune में काम करते हैं" in hindi["lawyers"][0]["reasons"]
    ai.replies["Reading"] = reading()
    assert chat(alice)["lawyers"] == []
    ai.replies["Reading"] = reading(area="tenancy", city="Shimla")
    away = chat(alice)
    assert "Shimla" in away["text"] and all(one["online"] for one in away["lawyers"])


def test_assistant_answers_from_the_records_only(alice, ai, services):
    ai.replies["Reading"] = reading(intent="about", lawyers=["LAW-001"])
    real, other = (services.lawyers.cases[i][0]["id"] for i in ("LAW-001", "LAW-002"))
    ai.replies["text"] = f"A road claim [{real}]. Another one [{other}]. A third [CASE-9999]."
    reply = chat(alice, "What has the first one done?", shown=["LAW-001", "LAW-002"])
    assert reply["text"] == f"A road claim [{real}]. Another one . A third ."
    assert [case["id"] for case in reply["cases"]] == [real]
    ai.replies["text"] = (
        f"One【{real}】. Two **{real}** – yes. Three (CASE-9999, {real.replace('-', chr(0x2011))})."
    )
    styles = chat(alice, "And now?", shown=["LAW-001"])["text"]
    assert styles == f"One[{real}]. Two [{real}] – yes. Three [{real}]."
    sent = str(ai.requests[-1])
    assert real in sent and other not in sent


def test_assistant_asks_when_the_lawyer_is_unclear(alice, ai):
    ai.replies["Reading"] = reading(intent="about", lawyers=["Sharma"])
    assert "Which lawyer" in chat(alice)["text"]
    ai.replies["Reading"] = reading(intent="about", lawyers=["Rohan Kulkarni"])
    ai.replies["text"] = "Road accidents."
    assert chat(alice)["lawyers"][0]["id"] == "LAW-001"
    ai.replies["Reading"] = reading(intent="other")
    assert "use Ask" in chat(alice)["text"]


@pytest.mark.parametrize("hiring", ["client", "firm"])
def test_requests_are_private(alice, bob, hiring):
    lawyer = alice.get(f"/lawyers?hiring={hiring}").json()["lawyers"][0]["id"]
    body = {"hiring": hiring, "about": "Help with a deposit"}
    sent = alice.post(f"/lawyers/{lawyer}/requests", json=body)
    assert sent.status_code == 201
    assert alice.post(f"/lawyers/{lawyer}/requests", json=body).status_code == 409
    address = f"/lawyers/requests/{sent.json()['id']}"
    assert bob.get("/lawyers/requests").json() == []
    assert bob.delete(address).status_code == 404
    assert len(alice.get("/lawyers/requests").json()) == 1
    assert alice.delete(address).status_code == 204
    assert alice.get("/lawyers/requests").json() == []


def test_unavailable_lawyer_cannot_be_asked(alice, services):
    busy = next(row["id"] for row in services.lawyers.rows if row["taking_clients"] != "True")
    body = {"hiring": "client", "about": "Help with a deposit"}
    assert alice.post(f"/lawyers/{busy}/requests", json=body).status_code == 409


def test_a_city_without_such_a_lawyer_is_said(alice, ai):
    need = {"intent": "find", "lawyers": [], "area": "cheque_bounce", "city": "Surat"}
    ai.replies["Reading"] = {**need, "language": "", "max_fee": 0, "in_danger": False}
    reply = chat(alice, "cheque bounce lawyer in Surat")
    assert "No lawyer for this is in Surat" in reply["text"]
    assert reply["lawyers"][0]["state"] == "Gujarat"
    ai.replies["Reading"]["city"] = ""
    assert "Tell me your city" in chat(alice, "cheque bounce lawyer")["text"]
