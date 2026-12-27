"""Open rules that combine what is known about a case. No trained model, and never a treatment.

The rules answer one question: does this case look like one where somebody should look at the
field before more money is spent? They never name a cause.
"""
from .vocab import MAX_QUESTIONS, STORY_FIELDS, UNKNOWN, VIEWS

VERSION = "rules-0.1"


def known(answers: dict, field: str) -> bool:
    return answers.get(field) not in (None, "", [], UNKNOWN)


def questions(answers: dict, asked: list[str]) -> list[str]:
    """Follow-up questions that could still help. At most two for a case, never one already answered."""
    wanted = [f for f in ("underside_signs", "curl_direction") if f not in answers]
    if "sprayed" in (answers.get("prior_actions") or []) and "spray_count" not in answers:
        wanted.insert(0, "spray_count")
    if "changing" not in answers:
        wanted.append("changing")
    return [f for f in wanted if f not in asked][:max(0, MAX_QUESTIONS - len(asked))]


def photo_state(media: list[dict], view: str) -> str:
    """good | poor | checking | none. The best photo of a view decides."""
    shots = [m for m in media if m["view"] == view and m["status"] == "stored" and m["sharing"] != "rejected"]
    if not shots:
        return "none"
    states = ["checking" if m["quality"] is None else "poor" if m["quality"].get("problems") else "good" for m in shots]
    return next(s for s in ("good", "checking", "poor") if s in states)


def missing(answers: dict, media: list[dict], context: dict) -> list[dict]:
    """Everything a reviewer would want and does not have, each with a reason where one is known."""
    out = []
    for view in VIEWS:
        state = photo_state(media, view)
        if state == "none":
            out.append({"item": f"photo_{view}", "reason": answers.get(f"skip_{view}") or "not_taken"})
        elif state == "poor":
            out.append({"item": f"photo_{view}", "reason": "poor_quality"})
    for f in STORY_FIELDS:
        if not known(answers, f):
            out.append({"item": f, "reason": "farmer_unsure" if answers.get(f) == UNKNOWN else "not_answered"})
    for name, state in context.items():
        if state["status"] != "done":
            out.append({"item": name, "reason": state.get("reason") or state["status"]})
    return out


def decide(answers: dict, media: list[dict], context: dict) -> dict:
    reasons = []
    sprayed = "sprayed" in (answers.get("prior_actions") or [])
    spending = answers.get("plan_next") == "spray" or answers.get("purchase_intent") == "yes"
    if sprayed and spending:
        reasons.append("repeat_spray_planned")
    if answers.get("spray_count") in ("two", "three_plus"):
        reasons.append("sprayed_more_than_once")
    if answers.get("spread") == "most_field":
        reasons.append("most_of_field_affected")
    if answers.get("changing") == "spreading" and answers.get("spread") in ("patches", "most_field"):
        reasons.append("spreading")

    photos = {v: photo_state(media, v) for v in VIEWS}
    leaf_seen = any(photos[v] in ("good", "checking") for v in ("leaf_top", "leaf_under"))
    unanswered = [f for f in ("onset", "spread", "prior_actions", "plan_next") if not known(answers, f)]
    gaps = missing(answers, media, context)

    if reasons:
        referral = "refer"
    elif not leaf_seen or len(unanswered) >= 2:
        referral = "deferred"  # too little to go on, so say so instead of guessing
    else:
        referral = "no_referral"

    if all(s == "none" for s in photos.values()) and not any(answers.get(f"skip_{v}") for v in VIEWS):
        step = "add_photo"
    elif reasons:
        step = "ask_inspection"
    elif "poor" in (photos["leaf_top"], photos["leaf_under"]):
        step = "retake_photo"
    elif photos["leaf_under"] == "none" and not answers.get("skip_leaf_under"):
        step = "add_underside"
    else:
        step = "send_for_review"
    return {"referral": referral, "reasons": reasons, "next_step": step, "cause": "unresolved",
            "observations": {k: v for k, v in answers.items() if known(answers, k) and not k.startswith("skip_")
                             and k not in ("story_text", "purchase_item", "purchase_amount_inr")},
            "photos": photos, "missing": gaps}
