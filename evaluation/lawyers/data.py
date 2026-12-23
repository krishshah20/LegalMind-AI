"""Makes 200 made-up lawyers for testing. None of them is a real person.

    python -m evaluation.lawyers.data

The same seed always gives the same file. Enrolment numbers start with TEST so that they can never
be taken for real ones, and there are no phone numbers or email addresses.
"""

import csv
import random
from pathlib import Path

FILE = Path(__file__).with_name("lawyers_200.csv")

AREAS = {
    "criminal_defence": "arrest, bail, FIR, theft, assault, murder, any criminal charge",
    "cyber_crime": "online fraud, hacking, UPI fraud, fake profile, digital arrest scam",
    "cheque_bounce": "a cheque that was returned unpaid, Section 138",
    "domestic_violence": "abuse by a spouse or family, dowry harassment",
    "drug_offences": "NDPS cases, drugs found or seized",
    "child_protection": "offences against children, POCSO",
    "white_collar_crime": "money laundering, bribery, company fraud, ED or CBI cases",
    "motor_accident": "road accident claims and driving offences",
    "divorce_family": "divorce, maintenance, child custody, marriage",
    "property": "land, title, builder delay, partition, registration",
    "tenancy": "rent, eviction, deposit, landlord and tenant",
    "employment": "salary not paid, dismissal, harassment at work, gratuity",
    "consumer": "defective product, poor service, refund, insurance refused",
    "tax_gst": "income tax and GST notices",
    "corporate": "company formation, contracts, shareholders, investment",
    "intellectual_property": "trademark, copyright, patent",
    "banking_recovery": "loan default, recovery agents, SARFAESI, insolvency",
    "wills_succession": "will, inheritance, succession certificate",
    "immigration": "visa, passport, citizenship",
    "public_law": "RTI, writ petitions, government service matters",
}
CITIES = [
    ("Ahmedabad", "Gujarat", "Gujarati"),
    ("Surat", "Gujarat", "Gujarati"),
    ("Vadodara", "Gujarat", "Gujarati"),
    ("Rajkot", "Gujarat", "Gujarati"),
    ("Mumbai", "Maharashtra", "Marathi"),
    ("Pune", "Maharashtra", "Marathi"),
    ("Nagpur", "Maharashtra", "Marathi"),
    ("Delhi", "Delhi", "Hindi"),
    ("Jaipur", "Rajasthan", "Hindi"),
    ("Lucknow", "Uttar Pradesh", "Hindi"),
    ("Indore", "Madhya Pradesh", "Hindi"),
    ("Patna", "Bihar", "Hindi"),
    ("Chandigarh", "Chandigarh", "Punjabi"),
    ("Kolkata", "West Bengal", "Bengali"),
    ("Bhubaneswar", "Odisha", "Odia"),
    ("Hyderabad", "Telangana", "Telugu"),
    ("Bengaluru", "Karnataka", "Kannada"),
    ("Chennai", "Tamil Nadu", "Tamil"),
    ("Kochi", "Kerala", "Malayalam"),
    ("Guwahati", "Assam", "Assamese"),
]
FIRST = [
    "Aarav",
    "Aditi",
    "Alok",
    "Amrita",
    "Anand",
    "Ananya",
    "Arjun",
    "Bhavna",
    "Chetan",
    "Deepa",
    "Dev",
    "Divya",
    "Farhan",
    "Gauri",
    "Harish",
    "Isha",
    "Jatin",
    "Kavita",
    "Kiran",
    "Leela",
    "Manish",
    "Meera",
    "Mohan",
    "Nadia",
    "Naveen",
    "Neha",
    "Nikhil",
    "Pooja",
    "Pranav",
    "Priya",
    "Rahul",
    "Rekha",
    "Rohan",
    "Sana",
    "Sanjay",
    "Shreya",
    "Sunil",
    "Tara",
    "Varun",
    "Zoya",
]
LAST = [
    "Agarwal",
    "Bose",
    "Chawla",
    "Das",
    "Desai",
    "Fernandes",
    "Ghosh",
    "Iyer",
    "Jain",
    "Joshi",
    "Kapoor",
    "Khan",
    "Kulkarni",
    "Kumar",
    "Mehta",
    "Menon",
    "Mishra",
    "Nair",
    "Patel",
    "Pillai",
    "Rao",
    "Reddy",
    "Saikia",
    "Shah",
    "Sharma",
    "Singh",
    "Sinha",
    "Thakur",
    "Varma",
    "Yadav",
]


def make(seed: int = 2026) -> list[dict[str, object]]:
    rng = random.Random(seed)
    names = [f"{first} {last}" for first in FIRST for last in LAST]
    rng.shuffle(names)
    rows: list[dict[str, object]] = []
    for city, state, local in CITIES:
        # Two areas each for ten lawyers, so every city has someone for all twenty areas.
        areas = list(AREAS)
        rng.shuffle(areas)
        for n in range(10):
            number = len(rows) + 1
            years = rng.randint(1, 32)
            languages = dict.fromkeys(
                [local, "English", *(["Hindi"] if rng.random() < 0.7 else [])]
            )
            third = [rng.choice([a for a in AREAS if a not in areas[n * 2 : n * 2 + 2]])]
            fee = round((300 + years * rng.randint(40, 130)) / 50) * 50
            rows.append(
                {
                    "id": f"LAW-{number:03}",
                    "name": f"Adv. {names[number - 1]}",
                    "enrolment_number": f"TEST/{number:04}/{2026 - years}",
                    "city": city,
                    "state": state,
                    "main_area": areas[n * 2],
                    "other_areas": ";".join([areas[n * 2 + 1], *(third if n % 2 else [])]),
                    "years_experience": years,
                    "languages": ";".join(languages),
                    "consultation_fee_inr": fee,
                    "online_consultation": rng.random() < 0.6,
                    "free_legal_aid_cases": rng.random() < 0.25,
                    "taking_clients": rng.random() < 0.85,
                    "open_to_law_firm_jobs": rng.random() < (0.5 if years < 10 else 0.15),
                    "test_rating": round(rng.triangular(2.8, 5, 4.3), 1),
                    "test_review_count": rng.randint(0, 120),
                    "fictional": True,
                }
            )
    return rows


def load() -> list[dict[str, str]]:
    with FILE.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


if __name__ == "__main__":
    lawyers = make()
    with FILE.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, list(lawyers[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(lawyers)
    print(f"Wrote {len(lawyers)} made-up lawyers to {FILE}")
