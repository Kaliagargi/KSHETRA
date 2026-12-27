"""Reads simple facts out of a grower's own words in Gujarati, Hindi or English.

This is a word list, not a language model. It only fills in what it recognises, and the grower
always sees the result and can correct it. The word lists need testing with real speakers.
"""
import re
import unicodedata

DIGITS = str.maketrans("૦૧૨૩૪૫૬૭૮૯०१२३४५६७८९", "01234567890123456789")

NUMBER_WORDS = {
    "એક": 1, "બે": 2, "ત્રણ": 3, "ચાર": 4, "પાંચ": 5, "છ": 6, "સાત": 7, "આઠ": 8, "દસ": 10, "પંદર": 15,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7, "आठ": 8, "दस": 10, "पंद्रह": 15,
    "one": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "ten": 10,
    "fifteen": 15,
}
UNITS = [
    (30, ("મહિના", "મહિનો", "મહિને", "महीने", "महीना", "month", "months")),
    (7, ("અઠવાડિયા", "અઠવાડિયું", "અઠવાડિયે", "अठवाडिया", "हफ्ते", "हफ्ता", "हफ़्ते", "सप्ताह", "week", "weeks")),
    (1, ("દિવસ", "દિવસથી", "દહાડા", "दिन", "दिनों", "day", "days")),
]
RECENT = ("ગઈકાલ", "ગઇકાલ", "આજે", "कल से", "आज", "yesterday", "today")

# Words that turn a sentence round. A sentence holding one is left for the grower to fill in.
NEGATIVE = ("નથી", "નહીં", "નહિ", "ન હતી", "नहीं", "नही", " not ", "n't", " no ", "never")
# Words about plans. A planned spray must not be stored as a spray that was done.
PLANNED = ("છાંટવાની", "છાંટવાનો", "છાંટવાનું", "છાંટીશ", "छिड़कूंगा", "छिड़कूंगी", "करूंगा", "करूंगी", "करने वाला",
           "करने वाली", "will ", "going to", "plan to", "planning", "want to", "should i")

PARTS = {
    "new_leaves": ("નવા પાન", "નવાં પાન", "કુમળા પાન", "કૂંપળ", "ટોચના પાન", "नई पत्ति", "नए पत्ते", "कोंपल", "new lea",
                   "young lea", "top lea"),
    "old_leaves": ("જૂના પાન", "જૂનાં પાન", "નીચેના પાન", "पुरानी पत्ति", "पुराने पत्ते", "old lea", "older lea", "lower lea"),
    "flowers": ("ફૂલ", "फूल", "flower"),
    "fruit": ("મરચાં પર", "મરચા પર", "ફળ", "फल", "मिर्च पर", "fruit", "pods"),
    "whole_plant": ("આખો છોડ", "આખા છોડ", "पूरा पौधा", "पूरे पौधे", "whole plant", "entire plant"),
}
SPREAD = {
    "most_field": ("આખા ખેતર", "આખું ખેતર", "બધા છોડ", "पूरे खेत", "सारे पौधे", "whole field", "entire field",
                   "all plants", "most of the field"),
    "patches": ("અમુક ભાગ", "અમુક જગ્યા", "कुछ हिस्से", "कुछ जगह", "patch"),
    "few_plants": ("થોડા છોડ", "અમુક છોડ", "कुछ पौधे", "कुछ पौधों", "few plants", "some plants"),
    "one_plant": ("એક છોડ", "एक पौधा", "एक पौधे", "one plant", "single plant"),
}
ACTIONS = {
    "sprayed": ("છાંટી", "છાંટ્યું", "છાંટ્યો", "છંટકાવ કર્યો", "સ્પ્રે કર્યો", "छिड़काव किया", "स्प्रे किया", "दवा डाली",
                "sprayed", "did a spray"),
    "fertiliser": ("ખાતર નાખ્યું", "ખાતર આપ્યું", "यूरिया डाला", "खाद डाली", "खाद दी", "applied urea", "gave urea",
                   "applied fertili", "gave fertili"),
    "removed_plants": ("છોડ ઉપાડ્યા", "છોડ કાઢી", "पौधे उखाड़", "पौधे निकाल", "removed plants", "pulled out", "uprooted"),
}


def _days(sentence: str) -> int | None:
    if any(w in sentence for w in RECENT):
        return 1
    for size, words in UNITS:
        for w in words:
            m = re.search(rf"(\S+)\s+{re.escape(w)}", sentence)
            if m:
                n = m.group(1)
                count = int(n) if n.isdigit() else NUMBER_WORDS.get(n)
                if count:
                    return count * size
    return None


def _bucket(days: int) -> str:
    return ("under_3_days" if days < 3 else "3_to_7_days" if days <= 7
            else "1_to_2_weeks" if days <= 14 else "over_2_weeks")


def extract(text: str) -> dict:
    """Return only the fields that were recognised. Anything missing stays unknown."""
    text = unicodedata.normalize("NFC", text).lower().translate(DIGITS)
    found: dict = {}
    parts, actions = set(), set()
    # "Sprayed twice, not helping" is two statements, so split at commas as well as full stops.
    for s in re.split(r"[.,;!?।\n]+", text):
        s = f" {s.strip()} "
        if any(w in s for w in NEGATIVE):
            continue
        planned = any(w in s for w in PLANNED)
        sprayed = not planned and any(w in s for w in ACTIONS["sprayed"])
        days = _days(s)
        # "Sprayed 5 days ago" dates the spray, not the symptoms.
        if days and not planned and not sprayed and "onset" not in found:
            found["onset"] = _bucket(days)
        parts |= {k for k, words in PARTS.items() if any(w in s for w in words)}
        for k, words in SPREAD.items():
            if "spread" not in found and any(w in s for w in words):
                found["spread"] = k
        if not planned:
            actions |= {k for k, words in ACTIONS.items() if any(w in s for w in words)}
    if parts:
        found["affected_parts"] = sorted(parts)
    if actions:
        found["prior_actions"] = sorted(actions)
    return found
