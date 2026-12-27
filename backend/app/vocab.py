"""Allowed answers. The phone app holds the matching words in three languages."""

UNKNOWN = "unknown"

CONSENTS = {"case_handling", "training", "external_processing", "display", "field_data", "follow_up"}
VIEWS = ("whole_plant", "leaf_top", "leaf_under")

ONE_OF = {
    "onset": {"under_3_days", "3_to_7_days", "1_to_2_weeks", "over_2_weeks"},
    "spread": {"one_plant", "few_plants", "patches", "most_field"},
    "changing": {"spreading", "same", "improving"},
    "curl_direction": {"up", "down", "both"},
    "spray_count": {"one", "two", "three_plus"},
    "plan_next": {"spray", "wait", "ask_someone", "remove_plants"},
    "purchase_intent": {"yes", "no"},
}
MANY_OF = {
    "affected_parts": {"new_leaves", "old_leaves", "flowers", "fruit", "whole_plant"},
    "prior_actions": {"sprayed", "fertiliser", "removed_plants", "changed_watering", "nothing"},
    "underside_signs": {"tiny_insects", "scratches", "webbing", "nothing_seen"},
}
TEXT = {"story_text": 2000, "purchase_item": 120}
SKIP_REASONS = {"cannot_reach", "camera_problem", "plant_gone", "no_time", "other"}
SKIPS = {f"skip_{v}" for v in VIEWS}

# Asked up front. The rest are follow-up questions, at most two for each case.
STORY_FIELDS = ("onset", "affected_parts", "spread", "prior_actions", "plan_next", "purchase_intent")
QUESTION_FIELDS = ("underside_signs", "curl_direction", "spray_count", "changing")
MAX_QUESTIONS = 2

FINDINGS = {"upward_curl", "downward_curl", "puckering", "vein_thickening", "yellowing", "scarring", "insects_visible",
            "webbing", "stunting", "leaf_spots", "looks_healthy", "photo_not_usable"}
CAUSES = {"thrips", "mites", "suspected_virus", "other", "unresolved"}
BASES = {"photo_review", "field_inspection", "documented_test"}

DISTRICTS = {  # approximate centres, one decimal place (about 10 km)
    "Ahmedabad": (23.0, 72.5), "Amreli": (21.6, 71.2), "Anand": (22.5, 72.9), "Aravalli": (23.5, 73.3),
    "Banaskantha": (24.2, 72.4), "Bharuch": (21.7, 73.0), "Bhavnagar": (21.8, 72.1), "Botad": (22.2, 71.7),
    "Chhota Udepur": (22.3, 74.0), "Dahod": (22.8, 74.3), "Dang": (20.8, 73.7), "Devbhumi Dwarka": (22.2, 69.6),
    "Gandhinagar": (23.2, 72.6), "Gir Somnath": (20.9, 70.5), "Jamnagar": (22.5, 70.1), "Junagadh": (21.5, 70.5),
    "Kheda": (22.8, 72.7), "Kutch": (23.3, 69.7), "Mahisagar": (23.1, 73.6), "Mehsana": (23.6, 72.4),
    "Morbi": (22.8, 70.8), "Narmada": (21.9, 73.5), "Navsari": (20.9, 73.0), "Panchmahal": (22.8, 73.6),
    "Patan": (23.8, 72.1), "Porbandar": (21.6, 69.6), "Rajkot": (22.3, 70.8), "Sabarkantha": (23.6, 73.0),
    "Surat": (21.2, 73.0), "Surendranagar": (22.7, 71.6), "Tapi": (21.1, 73.4), "Vadodara": (22.3, 73.2),
    "Valsad": (20.6, 73.0), "Vav-Tharad": (24.4, 71.6),
}


def clean(field: str, value):
    """Return a valid value, or raise ValueError."""
    if field in SKIPS:
        if value in SKIP_REASONS:
            return value
    elif field in TEXT:
        if value is None or isinstance(value, str) and len(value) <= TEXT[field]:
            return (value or "").strip()
    elif field == "purchase_amount_inr":
        if value is None or isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1e6:
            return value
    elif value == UNKNOWN and (field in ONE_OF or field in MANY_OF):
        return value
    elif field in ONE_OF:
        if isinstance(value, str) and value in ONE_OF[field]:
            return value
    elif field in MANY_OF:
        if isinstance(value, list) and value and all(isinstance(v, str) for v in value) \
                and set(value) <= MANY_OF[field]:
            for alone in ("nothing", "nothing_seen"):
                if alone in value and len(set(value)) > 1:
                    raise ValueError(f"{field}: '{alone}' cannot be combined with other answers")
            return sorted(set(value))
    raise ValueError(f"{field}: value not allowed")
