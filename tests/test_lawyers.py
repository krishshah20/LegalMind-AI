"""The made-up lawyers, and the rules that choose between them. No model is needed."""

import pytest

from evaluation.lawyers.data import AREAS, CITIES, load, make
from evaluation.lawyers.match import Need, find

LAWYERS = load()


def need(area="tenancy", city="Pune", language="", max_fee=0):
    return Need(area=area, city=city, language=language, max_fee=max_fee, in_danger=False)


def test_file_is_the_200_that_the_script_makes():
    assert [{k: str(v) for k, v in row.items()} for row in make()] == LAWYERS
    assert len({row["id"] for row in LAWYERS}) == len({row["name"] for row in LAWYERS}) == 200


def test_nobody_can_be_mistaken_for_a_real_lawyer():
    for row in LAWYERS:
        assert row["fictional"] == "True"
        assert row["enrolment_number"].startswith("TEST/")
        assert not {"phone", "email"} & set(row)


@pytest.mark.parametrize("area", AREAS)
def test_only_available_lawyers_for_the_area(area):
    for city, _, _ in CITIES:
        for lawyer in find(need(area, city), LAWYERS):
            assert area in [lawyer["main_area"], *lawyer["other_areas"].split(";")]
            assert lawyer["taking_clients"] == "True"
            assert lawyer["reasons"]


def test_nearest_first():
    shown = find(need(), LAWYERS)
    distance = [(x["city"] != "Pune") + (x["state"] != "Maharashtra") for x in shown]
    assert distance == sorted(distance)


def test_ratings_never_change_the_order():
    worse = [{**row, "test_rating": "1.0", "test_review_count": "0"} for row in LAWYERS]
    ids = [[row["id"] for row in find(need(), rows)] for rows in (LAWYERS, worse)]
    assert ids[0] == ids[1]


def test_language_and_budget_come_before_experience():
    first = find(need("tenancy", "Ahmedabad", "Gujarati"), LAWYERS)[0]
    assert "Gujarati" in first["languages"]
    assert all("Within your budget" not in x["reasons"] for x in find(need(max_fee=1), LAWYERS))
