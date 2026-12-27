"""Versioned, de-identified exports. Only cases with a permission in force today get in."""
import io
import json
import zipfile

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import cases
from .models import (Case, Consent, Curation, Export, ExportItem, FollowUp, Job, Media, ModelOutput, Review, UsageEvent,
                     User, now)
from .storage import store

NEEDS = {"training": "training", "evaluation": "training", "display": "display"}

README = """AgriNova case export
====================
cases.jsonl holds one case on each line.

inputs    What was known before the first specialist opinion. Only these may be given to a model.
labels    Specialist opinions. Never use them as inputs.
outcomes  What happened later. Never use them as inputs.
use       "cause_label" when specialists named a cause and did not disagree.
          "referral_testing" when the case stayed unresolved or they disagreed.

A label with provisional = true rests on photos only.
Split by farm_code, so that no farm is in both the training part and the test part.
Suggestions from the rules, the image model or Gemini are left out on purpose.
Before every use, check in the app that no case in this export has been withdrawn since.
"""


def why_not(db: Session, case: Case, purpose: str, practice: bool) -> str | None:
    """The reason a case stays out, or None if it can go in."""
    if case.withdrawn_at:
        return "withdrawn"
    if (case.kind == "demonstration") != practice:
        return "practice_case" if not practice else "real_case"
    if not cases.permissions(db, case)[NEEDS[purpose]]:
        return "no_permission"
    if case.status not in ("assessed", "unresolved"):
        return "not_closed"
    if not db.scalar(select(func.count()).select_from(Review).where(Review.case_id == case.id,
                                                                    Review.is_practice == practice)):
        return "no_review"
    curation = db.get(Curation, case.id)
    if not curation or not curation.eligible:
        return "not_curated"
    return None


def record(db: Session, case: Case, practice: bool) -> tuple[dict, list[Media]]:
    reviews = list(db.scalars(select(Review).where(Review.case_id == case.id, Review.is_practice == practice)
                              .order_by(Review.at)))
    first = reviews[0].at
    media = [m for m in cases.photos(db, case) if m.status == "stored" and m.sharing == "cleared"
             and m.view != "voice" and not m.follow_up_id and m.stored_at < first]
    before = [o for o in cases.history(db, case) if o.at < first]
    newest = {o.field: o for o in before}
    causes = sorted({c for r in reviews for c in r.causes} - {"unresolved"})
    split_opinion = cases.disagree(reviews)
    weather = db.scalar(select(Job).where(Job.case_id == case.id, Job.kind == "weather", Job.status == "done",
                                          Job.finished_at < first))
    satellite = db.scalar(select(Job).where(Job.case_id == case.id, Job.kind == "satellite", Job.status == "done",
                                            Job.finished_at < first))
    consent = db.scalar(select(Consent.version).where(Consent.case_id == case.id).order_by(Consent.id.desc()).limit(1))
    return {
        "case_id": case.code, "farm_code": case.owner.code, "plot_code": case.plot.code, "kind": case.kind,
        "consent_version": consent,
        "inputs": {
            "visit_date": case.visit_date.isoformat(), "district": case.plot.district, "crop": case.plot.crop,
            "planted_on": case.plot.planted_on and case.plot.planted_on.isoformat(), "variety": case.plot.variety,
            "irrigation": case.plot.irrigation, "language": case.language, "entered_by": case.entered_by,
            # Free text can hold names and places, so it is left out.
            "answers": {f: {"value": o.value, "source": o.source, "at": o.at.isoformat()} for f, o in newest.items()
                        if f not in ("story_text", "purchase_item")},
            "photos": [{"file": f"photos/{case.code}/{m.view}_{str(m.id)[:8]}.jpg", "view": m.view,
                        "captured_at": m.captured_at and m.captured_at.isoformat(), "quality": m.quality}
                       for m in media],
            "weather": weather and weather.result, "satellite": satellite and satellite.result},
        "labels": [{"reviewer": r.reviewer.code, "speciality": r.reviewer.speciality, "at": r.at.isoformat(),
                    "round": r.round, "findings": r.findings, "causes": r.causes, "basis": r.basis,
                    "certainty": r.certainty, "inspection_needed": r.inspection_needed, "provisional": r.provisional,
                    "practice": r.is_practice, "saw_suggestions_before": r.saw_suggestions_before} for r in reviews],
        "reviewers_disagree": split_opinion,
        "use": "cause_label" if causes and not split_opinion and case.status == "assessed" else "referral_testing",
        "outcomes": [{"at": f.done_at.isoformat(), **{k: v for k, v in f.answers.items() if k != "purchase_item"}}
                     for f in db.scalars(select(FollowUp).where(FollowUp.case_id == case.id,
                                                                FollowUp.status == "done"))],
    }, media


def create(db: Session, curator: User, purpose: str, practice: bool) -> tuple[Export, dict]:
    db.execute(text("SELECT pg_advisory_xact_lock(72001)"))  # one export at a time keeps the numbers in order
    chosen, left_out = [], {}
    # The lock holds off withdrawals until this export is saved, so that each of them can flag it.
    for case in db.scalars(select(Case).where(Case.status != "draft").order_by(Case.created_at)
                           .with_for_update(of=Case)):
        reason = why_not(db, case, purpose, practice)
        if reason:
            left_out[reason] = left_out.get(reason, 0) + 1
        else:
            chosen.append(case)
    number = (db.scalar(select(func.max(Export.number))) or 0) + 1
    export = Export(number=number, curator_id=curator.id, purpose=purpose, practice=practice,
                    storage_key=f"exports/export-{number:04d}-{purpose}.zip")
    db.add(export)
    db.flush()
    buf, lines = io.BytesIO(), []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for case in chosen:
            row, media = record(db, case, practice)
            lines.append(json.dumps(row, ensure_ascii=False))
            for info, m in zip(row["inputs"]["photos"], media, strict=True):
                z.writestr(info["file"], store.get(m.storage_key))
            db.add(ExportItem(export_id=export.id, case_id=case.id))
        manifest = {"export": number, "purpose": purpose, "created_at": now().isoformat(), "cases": len(chosen),
                    "practice": practice, "case_ids": [c.code for c in chosen], "left_out": left_out,
                    "warning": "PRACTICE DATA. Not field evidence." if practice else None}
        z.writestr("cases.jsonl", "".join(line + "\n" for line in lines))
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        z.writestr("README.txt", README)
    store.put(export.storage_key, buf.getvalue())
    return export, manifest


def numbers(db: Session) -> dict:
    """Plain counts for the pilot, always with the total they are out of. Practice cases are left out."""
    real = [c for c in db.scalars(select(Case).where(Case.kind == "prospective", Case.withdrawn_at.is_(None)))]
    sent = [c for c in real if c.submitted_at]
    minutes = sorted((c.submitted_at - c.created_at).total_seconds() / 60 for c in sent)
    turnaround, referral = [], {"needed": 0, "needed_and_referred": 0, "needed_but_missed": 0,
                                "needed_but_deferred": 0, "not_needed": 0, "not_needed_but_referred": 0,
                                "not_needed_but_deferred": 0, "specialists_differ": 0}
    unresolved = disagreements = corrections = unanswered = intended = bought = no_buy = 0
    for c in sent:
        found, rows = cases.answers(db, c), cases.history(db, c)
        corrections += sum(o.source == "corrected" for o in rows)
        unanswered += sum(not cases.decision.known(found, f) for f in cases.decision.STORY_FIELDS)
        intended += found.get("purchase_intent") == "yes"
        done = db.scalar(select(FollowUp).where(FollowUp.case_id == c.id, FollowUp.status == "done").limit(1))
        if done and found.get("purchase_intent") == "yes":
            bought += done.answers.get("purchased") == "yes"
            no_buy += done.answers.get("purchased") == "no"
        reviews = list(db.scalars(select(Review).where(Review.case_id == c.id, Review.is_practice.is_(False))
                                  .order_by(Review.at)))
        if not reviews:
            continue
        turnaround.append((reviews[0].at - c.submitted_at).total_seconds() / 3600)
        unresolved += c.status == "unresolved"
        disagreements += cases.disagree(reviews)
        told = db.scalar(select(ModelOutput).where(ModelOutput.case_id == c.id, ModelOutput.kind == "rules",
                                                   ModelOutput.at < reviews[0].at)
                         .order_by(ModelOutput.id.desc()).limit(1))
        needs = {r.inspection_needed for r in reviews if r.round == reviews[0].round}
        if len(needs) > 1:
            referral["specialists_differ"] += 1
            continue
        side, said = "needed" if needs.pop() else "not_needed", told.output["referral"]
        referral[side] += 1
        if said == "refer":
            referral["needed_and_referred" if side == "needed" else "not_needed_but_referred"] += 1
        elif said == "deferred":
            referral[f"{side}_but_deferred"] += 1
        elif side == "needed":
            referral["needed_but_missed"] += 1

    def middle(xs):
        xs = sorted(xs)
        return round((xs[(len(xs) - 1) // 2] + xs[len(xs) // 2]) / 2, 1) if xs else None

    ids = [c.id for c in real]
    retakes = db.scalar(select(func.count()).select_from(UsageEvent).where(UsageEvent.name == "retake",
                                                                           UsageEvent.case_id.in_(ids)))
    return {"started": len(real), "completed": len(sent), "farms": len({c.owner_id for c in real}),
            "median_minutes_to_submit": middle(minutes), "photo_retakes": retakes, "corrections": corrections,
            "unanswered_questions": unanswered, "reviewed": len(turnaround),
            "median_hours_to_review": middle(turnaround), "unresolved": unresolved, "disagreements": disagreements,
            "referral": referral, "purchases": {"intended": intended, "later_bought": bought,
                                                "later_did_not_buy": no_buy,
                                                "not_known": intended - bought - no_buy}}
