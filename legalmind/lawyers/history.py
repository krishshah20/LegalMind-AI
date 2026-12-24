"""Makes past cases and reviews for the 200 made-up lawyers. No person or case in them is real.

    python -m legalmind.lawyers.history

Cases have no party names, so that none of them can be taken for a real judgment.
"""

import csv
import random
from pathlib import Path
from typing import Any

from legalmind.lawyers.data import load

CASES_FILE = Path(__file__).with_name("lawyer_cases.csv")
REVIEWS_FILE = Path(__file__).with_name("lawyer_reviews.csv")
OUTCOMES = {"won": 48, "settled": 22, "partly won": 12, "lost": 12, "ongoing": 6}
# Serious criminal cases end with a decision, not with an agreement between two sides.
CRIMINAL = {"criminal_defence", "drug_offences", "child_protection", "white_collar_crime"}

HIGH_COURTS = {
    "Gujarat": "Gujarat High Court",
    "Maharashtra": "Bombay High Court",
    "Delhi": "Delhi High Court",
    "Rajasthan": "Rajasthan High Court",
    "Uttar Pradesh": "Allahabad High Court",
    "Madhya Pradesh": "Madhya Pradesh High Court",
    "Bihar": "Patna High Court",
    "Chandigarh": "Punjab and Haryana High Court",
    "West Bengal": "Calcutta High Court",
    "Odisha": "Orissa High Court",
    "Telangana": "Telangana High Court",
    "Karnataka": "Karnataka High Court",
    "Tamil Nadu": "Madras High Court",
    "Kerala": "Kerala High Court",
    "Assam": "Gauhati High Court",
}

# For each area: where such cases are heard, then (title, what happened, a win, a loss).
STORIES: dict[str, tuple[str, list[tuple[str, str, str, str]]]] = {
    "criminal_defence": (
        "Sessions Court",
        [
            ("Bail in a theft case", "The client was arrested after a shop theft complaint.", "Bail was granted within nine days.", "Bail was refused at this stage."),
            ("False assault complaint", "A neighbour dispute led to an FIR for assault.", "The FIR was quashed.", "The charge was upheld with a fine."),
            ("Anticipatory bail for a shopkeeper", "The client feared arrest over a business quarrel.", "Anticipatory bail was granted.", "Anticipatory bail was refused."),
        ],
    ),
    "cyber_crime": (
        "Cyber Crime Court",
        [
            ("UPI fraud on a retired teacher", "Money left the account after a fake customer care call.", "The bank returned the full amount.", "The money could not be traced."),
            ("Fake profile using a student's photos", "Photos were copied to a false account.", "The account was removed and the person was charged.", "The person behind it was not identified."),
            ("Digital arrest scam", "Callers posing as police made the client transfer savings.", "Most of the money was frozen in time and returned.", "The money had already been withdrawn."),
        ],
    ),
    "cheque_bounce": (
        "Magistrate Court",
        [
            ("Supplier's cheque of 4 lakh rupees returned", "A buyer's cheque was returned for lack of funds.", "The buyer was ordered to pay with compensation.", "The complaint failed because the notice was sent late."),
            ("Friendly loan not repaid", "A cheque given for a personal loan was returned.", "The full loan was repaid.", "The loan could not be proved."),
            ("Defence for a stolen cheque", "The client was accused over a cheque that had been stolen.", "The complaint was dismissed.", "The client had to pay the amount."),
        ],
    ),
    "domestic_violence": (
        "Magistrate Court",
        [
            ("Protection order for a mother of two", "The client faced violence at home.", "A protection order and monthly support were granted.", "The order was refused for lack of proof."),
            ("Right to stay in the shared home", "The client was locked out by the in-laws.", "The right to live in the home was restored.", "The court ordered rent support in place of the home."),
            ("Dowry harassment complaint", "Repeated demands were made after the wedding.", "Charges were framed and the gifts were returned.", "The complaint was closed."),
        ],
    ),
    "drug_offences": (
        "Special NDPS Court",
        [
            ("Small quantity found in a hostel", "A student was arrested after a room search.", "Bail was granted and the case ended with counselling.", "Bail was refused twice."),
            ("Search without a proper witness", "The police did not follow the search procedure.", "The client was acquitted because the search was faulty.", "The search was held to be valid."),
        ],
    ),
    "child_protection": (
        "Special POCSO Court",
        [
            ("Support for a child witness", "The family needed help to give evidence safely.", "Evidence was recorded on video and the accused was convicted.", "The accused was acquitted."),
            ("Interim compensation for a child", "The family asked for money for treatment.", "Interim compensation was paid.", "Compensation was refused at this stage."),
        ],
    ),
    "white_collar_crime": (
        "Special Court",
        [
            ("Accountant named in a company fraud", "The client was charged for entries made by others.", "The client was discharged.", "The trial was ordered to go on."),
            ("Bank account frozen in an inquiry", "Salaries could not be paid.", "The account was released.", "The freeze was extended."),
            ("Bribery trap case", "A clerk was accused of taking a bribe.", "The client was acquitted for lack of proof of a demand.", "The conviction was upheld."),
        ],
    ),
    "motor_accident": (
        "Motor Accident Claims Tribunal",
        [
            ("Claim for a delivery rider's injuries", "A car hit the rider at a crossing.", "Compensation of 11 lakh rupees was awarded.", "The claim was reduced because of shared fault."),
            ("Family's claim after a fatal accident", "The insurer denied that the policy was valid.", "The insurer was ordered to pay.", "The claim was rejected against the insurer."),
            ("Hit and run on a highway", "The vehicle was not found at first.", "Compensation was paid from the public fund.", "The claim was filed too late."),
        ],
    ),
    "divorce_family": (
        "Family Court",
        [
            ("Divorce by mutual consent", "Both sides agreed after two years apart.", "The divorce was granted in seven months.", "One side withdrew consent."),
            ("Custody of a six-year-old", "Both parents asked for custody.", "Custody was granted with visiting days for the other parent.", "Custody went to the other parent."),
            ("Monthly maintenance not paid", "Payments had stopped for ten months.", "The unpaid amount was recovered.", "The monthly amount was lowered."),
        ],
    ),
    "property": (
        "Civil Court",
        [
            ("Flat handed over three years late", "A builder missed the promised date.", "Interest was awarded for the whole delay.", "The delay was accepted as beyond the builder's control."),
            ("Partition of a family house", "Four heirs could not agree on shares.", "The house was divided by order of the court.", "The claim to a larger share was refused."),
            ("Neighbour built over the boundary", "A wall was built on the client's land.", "The wall was ordered to be removed.", "The boundary was found to be correct."),
        ],
    ),
    "tenancy": (
        "Rent Court",
        [
            ("Deposit not returned after moving out", "The landlord kept the whole deposit for painting.", "The deposit was returned with interest.", "Part of the deposit was kept for damage."),
            ("Eviction without notice", "The landlord changed the locks.", "The tenant was let back in and paid damages.", "The eviction was allowed after a short extension."),
            ("Tenant had not paid for eight months", "The owner needed the flat and the unpaid rent.", "The flat was vacated and the rent was recovered.", "The tenant was given more time."),
        ],
    ),
    "employment": (
        "Labour Court",
        [
            ("Three months of salary not paid", "A company stopped paying before it closed an office.", "All unpaid salary was recovered.", "The company had no money left to pay."),
            ("Dismissal without an inquiry", "The client was dismissed by email.", "The client got the job back with back pay.", "The dismissal was held to be valid."),
            ("Gratuity refused after nine years", "The employer said that service was broken.", "Gratuity was paid with interest.", "The claim was refused for one period."),
        ],
    ),
    "consumer": (
        "Consumer Commission",
        [
            ("Health insurance claim refused", "The insurer said an illness was not declared.", "The claim was paid in full.", "The refusal was upheld."),
            ("Faulty refrigerator not replaced", "Four repairs did not help.", "The price was refunded with costs.", "Only a free repair was ordered."),
            ("Coaching fees not refunded", "The student left in the first week.", "Most of the fee was refunded.", "The refund was refused."),
        ],
    ),
    "tax_gst": (
        "Tax Tribunal",
        [
            ("GST registration cancelled by mistake", "A trader could not send invoices.", "The registration was restored.", "The trader had to register again."),
            ("Income tax notice for a cash deposit", "The money came from a land sale.", "The extra tax was removed.", "Part of the extra tax was upheld."),
            ("Input tax credit refused", "The supplier had not filed returns.", "The credit was allowed.", "The credit was refused."),
        ],
    ),
    "corporate": (
        "Company Law Tribunal",
        [
            ("Founder removed from the board", "Two founders fell out over funding.", "The removal was set aside.", "The removal was held to be valid."),
            ("Unpaid invoice between two companies", "Work was delivered but not paid for.", "The full invoice was paid.", "The claim was sent to arbitration."),
            ("Minority shareholder's complaint", "Accounts were not shared for three years.", "The accounts were opened and the shares were bought at a fair price.", "The complaint was dismissed."),
        ],
    ),
    "intellectual_property": (
        "Commercial Court",
        [
            ("Snack brand copied by a rival", "A similar name and packet were sold nearby.", "The rival was ordered to stop.", "The names were found to be different enough."),
            ("Software code reused without a licence", "A former partner sold the same product.", "Damages were paid.", "Copying could not be proved."),
            ("Trademark application opposed", "A larger company objected to the name.", "The trademark was registered.", "The application was refused."),
        ],
    ),
    "banking_recovery": (
        "Debts Recovery Tribunal",
        [
            ("Threats by loan recovery agents", "Agents called the client's family and office.", "The calls stopped and compensation was paid.", "The complaint was closed with a warning."),
            ("Home auction by a bank", "Two instalments were missed during an illness.", "The auction was stopped and the loan was rescheduled.", "The auction was allowed."),
            ("Small company could not repay", "Orders fell and the loan became overdue.", "A repayment plan was approved.", "The company was wound up."),
        ],
    ),
    "wills_succession": (
        "Civil Court",
        [
            ("Will challenged by a brother", "He said that the signature was false.", "The will was accepted.", "The will was rejected."),
            ("Succession certificate for bank deposits", "The bank asked for proof of the heirs.", "The certificate was granted in five months.", "The certificate was delayed by an objection."),
            ("Daughter left out of an inheritance", "Family land was divided between the sons only.", "The daughter received an equal share.", "The claim was refused as too late."),
        ],
    ),
    "immigration": (
        "High Court",
        [
            ("Passport held back over an old complaint", "The police check mentioned a closed case.", "The passport was issued.", "The client was told to clear the case first."),
            ("Student visa refused", "The papers on funding were unclear.", "The visa was granted on a new application.", "The refusal stayed."),
        ],
    ),
    "public_law": (
        "High Court",
        [
            ("Pension stopped after a records error", "A retired clerk lost the pension for a year.", "The pension was restored with the unpaid amount.", "The department was given more time."),
            ("RTI request not answered", "The office did not reply for six months.", "The information was given and the office was fined.", "The information was held to be exempt."),
            ("Appointment letter withdrawn", "A selected candidate was refused the post.", "The appointment was restored.", "The selection was cancelled for all."),
        ],
    ),
}  # fmt: skip

GOOD = [
    "Explained every step in simple words.",
    "Replied quickly and was always prepared.",
    "Honest about the chances from the first day.",
    "The fee was clear and nothing was added later.",
    "Kept us calm during a hard time.",
    "Knew the papers better than we did.",
]
MIXED = [
    "Good work, but it was hard to reach by phone.",
    "The result was fine, although it took longer than promised.",
    "Helpful, but the papers came at the last minute.",
]
BAD = [
    "Hearings were missed and we were not told.",
    "Did not explain what was happening.",
]


def make(seed: int = 2026) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = random.Random(seed)
    cases: list[dict[str, Any]] = []
    reviews: list[dict[str, Any]] = []
    for lawyer in load():
        years = int(lawyer["years_experience"])
        others = lawyer["other_areas"].split(";")
        told: set[tuple[str, str, int]] = set()
        for _ in range(min(12, 3 + years // 3)):
            area = lawyer["main_area"] if rng.random() < 0.6 else rng.choice(others)
            court, stories = STORIES[area]
            title, story, win, loss = rng.choice(stories)
            chances = {k: v for k, v in OUTCOMES.items() if k != "settled" or area not in CRIMINAL}
            outcome = rng.choices(list(chances), list(chances.values()))[0]
            year = 2026 if outcome == "ongoing" else rng.randint(max(2005, 2026 - years), 2025)
            if (area, title, year) in told:
                continue
            told.add((area, title, year))
            high = court == "High Court" or rng.random() < 0.15
            result = {
                "won": win,
                "lost": loss,
                "settled": "Both sides settled before the final order.",
                "partly won": "The court accepted some of the arguments.",
                "ongoing": "The next hearing is awaited.",
            }[outcome]
            cases.append(
                {
                    "id": f"CASE-{len(cases) + 1:04}",
                    "lawyer_id": lawyer["id"],
                    "area": area,
                    "title": title,
                    "year": year,
                    "court": HIGH_COURTS[lawyer["state"]] if high else f"{court}, {lawyer['city']}",
                    "outcome": outcome,
                    "summary": f"{story} {result}",
                    "fictional": True,
                }
            )
        for text in rng.sample(GOOD, min(2, int(lawyer["test_review_count"]))) + (
            [rng.choice(MIXED if float(lawyer["test_rating"]) >= 3.6 else BAD)]
            if int(lawyer["test_review_count"]) > 2
            else []
        ):
            stars = 5 if text in GOOD else 3 if text in MIXED else 2
            reviews.append(
                {
                    "lawyer_id": lawyer["id"],
                    "stars": stars,
                    "text": text,
                    "year": rng.randint(max(2020, 2026 - years), 2026),
                    "fictional": True,
                }
            )
    return cases, reviews


def read(file: Path) -> list[dict[str, str]]:
    with file.open(encoding="utf-8", newline="") as opened:
        return list(csv.DictReader(opened))


if __name__ == "__main__":
    for path, rows in zip((CASES_FILE, REVIEWS_FILE), make(), strict=True):
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        print(f"Wrote {len(rows)} made-up rows to {path}")
