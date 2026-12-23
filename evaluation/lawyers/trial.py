"""Measures how well a described problem reaches the right lawyers.

    python -m evaluation.lawyers.trial gemini:gemini-flash-lite-latest

The problems and their expected answers were written by hand for this project.
"""

import json
import sys
import time
from pathlib import Path

from evaluation.lawyers.data import load
from evaluation.lawyers.match import STATES, Need, by_keywords, find, understand
from legalmind.config import Settings
from legalmind.errors import AppError
from legalmind.llm import build_gateway

# Problem, expected area, city, spoken language, highest fee
CASES: list[tuple[str, str, str, str, int]] = [
    ("My landlord in Pune won't return my 60,000 deposit.", "tenancy", "Pune", "", 0),
    ("The police took my brother from our home in Patna last night, we need bail.", "criminal_defence", "Patna", "", 0),
    ("I lost 2 lakh to a man on video call who said he was CBI. I live in Delhi.", "cyber_crime", "Delhi", "", 0),
    ("A customer's cheque of 5 lakh came back unpaid. My shop is in Surat.", "cheque_bounce", "Surat", "", 0),
    ("My husband hits me and his family wants more dowry. Jaipur.", "domestic_violence", "Jaipur", "", 0),
    ("We both want to end our marriage peacefully. We live in Kochi.", "divorce_family", "Kochi", "", 0),
    ("The builder in Bengaluru is three years late giving me my flat.", "property", "Bengaluru", "", 0),
    ("My company in Hyderabad has not paid my salary for four months.", "employment", "Hyderabad", "", 0),
    ("Health insurance refused my hospital claim. Chennai. I can pay 1500 at most.", "consumer", "Chennai", "", 1500),
    ("Someone is selling shoes with my brand name in Mumbai.", "intellectual_property", "Mumbai", "", 0),
    ("I got a GST notice for my shop in Indore.", "tax_gst", "Indore", "", 0),
    ("Father died without a will and my brothers won't share. Kolkata.", "wills_succession", "Kolkata", "", 0),
    ("A truck hit my scooter in Nagpur and I broke my leg. I want compensation.", "motor_accident", "Nagpur", "", 0),
    ("The passport office in Guwahati keeps rejecting my application.", "immigration", "Guwahati", "", 0),
    ("My RTI got no reply for 90 days from the Bhubaneswar office.", "public_law", "Bhubaneswar", "", 0),
    ("We are three friends starting a company in Chandigarh and need a shareholder agreement.", "corporate", "Chandigarh", "", 0),
    ("Recovery agents shout outside my house in Lucknow for a personal loan.", "banking_recovery", "Lucknow", "", 0),
    ("Police say they found ganja in my son's bag in Mumbai.", "drug_offences", "Mumbai", "", 0),
    ("ED sent me a summons about money laundering. I am in Delhi and want to speak Hindi.", "white_collar_crime", "Delhi", "Hindi", 0),
    ("A teacher touched my 9 year old daughter. Vadodara.", "child_protection", "Vadodara", "", 0),
    ("मकान मालिक मेरी जमा राशि नहीं लौटा रहा। मैं इंदौर में रहता हूँ।", "tenancy", "Indore", "", 0),
    ("पटना में मेरे भाई को पुलिस ने गिरफ्तार कर लिया है, ज़मानत चाहिए।", "criminal_defence", "Patna", "", 0),
    ("मेरे खाते से UPI से 80,000 रुपये चले गए। लखनऊ।", "cyber_crime", "Lucknow", "", 0),
    ("जयपुर में कंपनी ने मुझे बिना कारण नौकरी से निकाल दिया।", "employment", "Jaipur", "", 0),
    ("मेरा दिया हुआ चेक नहीं, मुझे मिला चेक बाउंस हुआ है। दिल्ली।", "cheque_bounce", "Delhi", "", 0),
    ("पति रोज़ मारता है, दहेज मांगता है। मैं लखनऊ में हूँ।", "domestic_violence", "Lucknow", "", 0),
    ("मैं अब सूरत में हूँ लेकिन ज़मीन का झगड़ा पटना में है।", "property", "Patna", "", 0),
    ("मकान मालिक घर खाली करने की धमकी दे रहा है। मुंबई। फीस 1000 तक।", "tenancy", "Mumbai", "", 1000),
    ("મકાનમાલિક મારી ડિપોઝિટ પાછી આપતો નથી. હું અમદાવાદમાં રહું છું.", "tenancy", "Ahmedabad", "", 0),
    ("સુરતમાં મારો ચેક બાઉન્સ થયો છે, સામેવાળો પૈસા આપતો નથી.", "cheque_bounce", "Surat", "", 0),
    ("રાજકોટમાં મારા પતિથી છૂટાછેડા લેવા છે. ગુજરાતીમાં વાત કરવી છે.", "divorce_family", "Rajkot", "Gujarati", 0),
    ("વડોદરામાં પિતાજીની મિલકતમાં ભાઈ ભાગ આપતો નથી, વસિયત નથી.", "wills_succession", "Vadodara", "", 0),
    ("અમદાવાદમાં કંપનીએ ત્રણ મહિનાનો પગાર આપ્યો નથી.", "employment", "Ahmedabad", "", 0),
    ("સુરતમાં ટ્રકે મારી બાઇકને ટક્કર મારી, વળતર જોઈએ છે.", "motor_accident", "Surat", "", 0),
    ("mera makan malik deposit wapas nahi de raha, Pune mein", "tenancy", "Pune", "", 0),
    ("Delhi me online fraud ho gaya, 50 hazar chale gaye", "cyber_crime", "Delhi", "", 0),
    ("biwi se talaq chahiye, main Nagpur se hoon", "divorce_family", "Nagpur", "", 0),
    ("naya phone kharab nikla, dukandar paise wapas nahi karta. Jaipur. 800 se zyada nahi de sakta", "consumer", "Jaipur", "", 800),
    ("Ahmedabad ma mara bhai ne police pakdi gai chhe, jamin joie", "criminal_defence", "Ahmedabad", "", 0),
    ("builder ne flat ka possession nahi diya, Surat", "property", "Surat", "", 0),
]  # fmt: skip


def right_lawyers(need: Need, area: str, city: str) -> bool:
    """Every suggested lawyer handles the area, and the first one works in the city if anyone does."""
    lawyers = load()
    shown = find(need, lawyers)
    best = find(Need(area=area, city=city, language="", max_fee=0, in_danger=False), lawyers)
    fits = all(area in [x["main_area"], *x["other_areas"].split(";")] for x in shown)
    near = [x["city"] == city or x["state"] == STATES[city] for x in shown[:1]]
    wanted = [x["city"] == city or x["state"] == STATES[city] for x in best[:1]]
    return bool(shown) and fits and near == wanted


def main(route: str, pause: float) -> None:
    llm = build_gateway(Settings().model_copy(update={"llm_routes": route}))
    rows = []
    for problem, area, city, language, fee in CASES:
        row = {"problem": problem, "expected": [area, city, language, fee]}
        simple = by_keywords(problem)
        row["keywords"] = simple.area == area and right_lawyers(simple, area, city)
        try:
            started = time.perf_counter()
            need = understand(llm, problem)
            row |= {
                "seconds": round(time.perf_counter() - started, 1),
                "found": need.model_dump(),
                "area": need.area == area,
                "city": need.city == city,
                "language": need.language == language,
                "fee": need.max_fee == fee,
                "lawyers": right_lawyers(need, area, city),
            }
        except AppError as error:
            row["error"] = str(error)
        rows.append(row)
        time.sleep(pause)
    done = [row for row in rows if "error" not in row]
    checks = ("area", "city", "language", "fee", "lawyers")
    summary = {
        "model": route,
        "problems": len(rows),
        "answered": len(done),
        "right": {name: sum(row[name] for row in done) for name in checks},
        "right_with_keywords_only": sum(row["keywords"] for row in rows),
        "median_seconds": sorted(row["seconds"] for row in done)[len(done) // 2] if done else None,
    }
    name = route.split(":")[-1].replace("/", "_")
    out = Path(__file__).with_name(f"trial_{name}.json")
    text = json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1)
    out.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=1))
    for row in done:
        if not all(row[name] for name in checks):
            print("MISSED", row["problem"], "| expected", row["expected"], "| got", row["found"])


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 4.2)
