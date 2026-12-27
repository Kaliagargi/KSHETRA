# How it decides, and what is still open

## What the blueprint asked for, and where it is

| Rule | Where |
| --- | --- |
| The plan to buy is recorded before any guidance | `routes/cases.py`, `_intent_first` |
| At most two follow-up questions, none already answered | `decision.py`, `questions` |
| The rules never name a cause | `decision.py`, `decide` |
| Specialists answer before seeing suggestions or each other's opinions | `cases.py`, `view` |
| A repeated or broken upload still gives one case | IDs made on the phone, `routes/cases.py` |
| Missing evidence is always listed, with a reason | `decision.py`, `missing` |
| Withdrawn training permission removes a case from new exports and flags old ones | `cases.py`, `withdraw`; `exports.py` |
| Specialist opinions, outcomes and suggestions are never model inputs | `exports.py`, `record` |
| Practice and real cases never mix | `cases.py`, `assign_automatically`; `exports.py` |

## The rules

The app suggests an inspection when at least one of these is true: the grower has sprayed and plans to spend
again, has sprayed more than once, most of the field is affected, or it is spreading in patches or across the
field. If there is no usable leaf photo, or two of the main questions are open, it says it has too little to go on.

These rules are a starting point written by the developers. **A plant pathologist and an entomologist
should check them**, together with the review form and the follow-up questions.

## Outside services

| Service | What is sent | When |
| --- | --- | --- |
| Open-Meteo | District centre, or the marked field rounded to about 1 km, and dates | Weather permission |
| Sentinel-2 archive on AWS | Requests for the picture tiles that cover the field | Same permission, and a marked field |
| OpenFreeMap | The map area on screen | When a map is open |
| Gemini | Fixed-choice answers, up to three photos, or the voice note | Off by default. Separate permission |

Gemini can only pick from fixed lists, so it cannot pass on a cause, product or dose. A reply that goes outside the
lists is dropped and the rules carry on. A voice note can contain a name or place if the grower says one.

## Choices that differ from the blueprint

- **Growers have no login.** The phone gets a private key and a recovery code, so no name or number is needed.
  Losing both the phone and the code means losing access to the reports.
- **Doubtful photos wait for the curator.** Software cannot reliably spot every person or unrelated picture,
  so the check holds back what looks doubtful. A face that is small, turned or covered can be missed.
- **Reviewer screens are in English only.**
- **Historical cases** can be added by a curator through the API. There is no screen for it yet.

## Still open

- Gujarati and Hindi wording has not been checked by native speakers, and neither has the word list that reads the
  grower's own text (`extract.py`).
- Photo cut-offs for blur, light and "looks like a plant" were chosen by hand, without real field photos.
- Access, ownership, how long data is kept and what is deleted on withdrawal need to be agreed with the
  field partner before the first real case. Nothing is deleted automatically today.
- The app does not check anyone's age or identity.
- Gemini has been tested only with stand-in replies, because no key or approval was available.
- District positions are approximate centres.
