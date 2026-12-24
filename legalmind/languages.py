"""The languages an answer can be written in. Search always runs in English."""

import re
from typing import Literal

Language = Literal["en", "hi", "gu"]

NAMES: dict[Language, str] = {"en": "English", "hi": "Hindi", "gu": "Gujarati"}
SCRIPTS: dict[Language, re.Pattern[str]] = {
    "hi": re.compile("[\u0900-\u097f]"),
    "gu": re.compile("[\u0a80-\u0aff]"),
}

# Fixed text that the system writes around what the model found.
WORDS: dict[Language, dict[str, str]] = {
    "hi": {
        "I could not find this in your documents.": "मुझे यह आपके दस्तावेज़ों में नहीं मिला।",
        "For a question about the law in general, turn on Web below the question box.": "कानून के बारे में आम सवाल के लिए, सवाल के बॉक्स के नीचे वेब चालू करें।",
        "General information, not legal advice. It comes from short summaries prepared on 24 December 2026, not from the official text.": "यह सामान्य जानकारी है, कानूनी सलाह नहीं। यह 24 दिसंबर 2026 को बने छोटे सारांशों से है, कानून के सरकारी पाठ से नहीं।",
        "Nothing matching this request was found.": "इससे मेल खाने वाली कोई जानकारी नहीं मिली।",
        "No clauses were found.": "कोई खंड नहीं मिला।",
        "No risky terms were identified in the text.": "इस पाठ में कोई जोखिम वाली शर्त नहीं पहचानी गई।",
        "Key facts": "मुख्य बातें",
        "Risks": "जोखिम",
        "Clauses": "खंड",
        "Item": "विषय",
        "Value": "जानकारी",
        "Source": "स्रोत",
        "Clause": "खंड",
        "Meaning": "मतलब",
        "Text": "मूल पाठ",
        "Why": "क्यों",
        "Consider": "सुझाव",
        "High": "ज़्यादा",
        "Medium": "मध्यम",
        "Low": "कम",
    },
    "gu": {
        "I could not find this in your documents.": "મને આ તમારા દસ્તાવેજોમાં મળ્યું નથી.",
        "For a question about the law in general, turn on Web below the question box.": "કાયદા વિશેના સામાન્ય સવાલ માટે, સવાલના બોક્સની નીચે વેબ ચાલુ કરો.",
        "General information, not legal advice. It comes from short summaries prepared on 24 December 2026, not from the official text.": "આ સામાન્ય માહિતી છે, કાનૂની સલાહ નથી. તે 24 ડિસેમ્બર 2026ના રોજ બનાવેલા ટૂંકા સારાંશમાંથી છે, કાયદાના સરકારી લખાણમાંથી નહીં.",
        "Nothing matching this request was found.": "આને મળતી કોઈ માહિતી મળી નથી.",
        "No clauses were found.": "કોઈ કલમ મળી નથી.",
        "No risky terms were identified in the text.": "આ લખાણમાં કોઈ જોખમી શરત ઓળખાઈ નથી.",
        "Key facts": "મુખ્ય બાબતો",
        "Risks": "જોખમો",
        "Clauses": "કલમો",
        "Item": "વિષય",
        "Value": "માહિતી",
        "Source": "સ્ત્રોત",
        "Clause": "કલમ",
        "Meaning": "અર્થ",
        "Text": "મૂળ લખાણ",
        "Why": "કેમ",
        "Consider": "સૂચન",
        "High": "વધારે",
        "Medium": "મધ્યમ",
        "Low": "ઓછું",
    },
}


def language_of(text: str, preferred: Language) -> Language:
    """The language of the question if its letters show it, else the one the user chose.

    Hindi typed in English letters cannot be told from English, so the choice decides.
    """
    counts = {language: len(script.findall(text)) for language, script in SCRIPTS.items()}
    best = max(counts, key=lambda language: counts[language])
    return best if counts[best] >= 3 else preferred


def say(text: str, language: Language) -> str:
    return WORDS.get(language, {}).get(text, text)


def instruction(language: Language) -> str:
    """One line for the model. Empty for English, so those prompts stay as they were measured."""
    if language == "en":
        return ""
    return (
        f"Write in {NAMES[language]}, in its own script, with short sentences and everyday words "
        "that someone without legal training understands. Explain a legal term when it first "
        "appears. Keep file names as they are and write numbers with the digits 0 to 9. Use source "
        "markers such as [S2] only where they were asked for. A quote copied from a source stays in "
        "the language of the source. Add no condition, reason, exception or example that the sources "
        "do not state, and stop when the question is answered."
    )
