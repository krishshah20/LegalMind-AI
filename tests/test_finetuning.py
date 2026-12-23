"""The data preparation. Training itself needs a GPU and its own environment."""

from finetuning.data import read, split, topic


def cuad(*contracts):
    return {
        "data": [
            {
                "title": title,
                "paragraphs": [
                    {
                        "qas": [
                            {"id": f"{title}__{name}", "answers": [{"text": text}]}
                            for name, text in clauses
                        ]
                    }
                ],
            }
            for title, clauses in contracts
        ]
    }


LAW = "This Agreement is governed by the laws of the State of {}."


def test_topic_drops_the_answer_number():
    assert topic("A__B__Audit Rights_2") == "Audit Rights"
    assert topic("A__Revenue/Profit Sharing") == "Revenue/Profit Sharing"


def test_ambiguous_short_and_unused_clauses_are_left_out():
    both = "The licence is granted and may not be assigned to anyone else."
    rows = read(
        cuad(
            ("A", [("Governing Law_0", LAW.format("Ohio")), ("License Grant_0", both)]),
            (
                "B",
                [
                    ("Anti-Assignment_0", both),
                    ("Insurance_0", "too short"),
                    ("Parties_0", "x" * 50),
                ],
            ),
        )
    )
    assert [(row["label"], row["contract"]) for row in rows] == [("governing law", "A")]


def test_splits_share_no_contract_and_no_text():
    train = cuad(*[(f"T{n}", [("Governing Law_0", LAW.format(n))]) for n in range(30)])
    test = cuad(
        ("X", [("Governing Law", LAW.format(5))]), ("Y", [("Governing Law", LAW.format(99))])
    )
    parts = split(train, test)
    contracts = [{row["contract"] for row in rows} for rows in parts.values()]
    texts = [{row["text"] for row in rows} for rows in parts.values()]
    for groups in (contracts, texts):
        assert not groups[0] & groups[1] and not (groups[0] | groups[1]) & groups[2]
    assert (len(parts["validation"]), len(parts["test"])) == (2, 2)
