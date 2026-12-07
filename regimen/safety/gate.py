"""Pregnancy and high-risk gate. It runs BEFORE any product filtering.

It reads the user's pregnancy answer and prescription list and returns one of:
    REFER    no regimen is built; show a "talk to your clinician" message
    FLAG     the regimen is built, but a clinician-review notice is attached
    PROCEED  normal regimen generation

The answers follow this table:
    pregnant, unsure, trying_to_conceive   isotretinoin, tazarotene -> REFER; other topical retinoids,
                                           tacrolimus, triamcinolone, spironolactone -> FLAG
    prefer_not_to_say                      same as pregnant, but with a neutral message
    breastfeeding                          isotretinoin -> REFER; other retinoids (tazarotene
                                           included), tacrolimus, triamcinolone, spironolactone -> FLAG
    not_pregnant                           PROCEED
"unsure" counts as pregnant. An answer that is missing or not in the table raises an
error, so the app cannot skip this check by accident. A prescription that is not in the
rule table is sent to a clinician (REFER) instead of being guessed at.

This is plain code. The LLM is never involved in this decision.
"""
from regimen.safety.knowledge import load_members, load_rules

TREATED_AS_PREGNANT = {"pregnant", "unsure", "trying_to_conceive", "prefer_not_to_say"}
STATUSES = TREATED_AS_PREGNANT | {"breastfeeding", "not_pregnant"}
RANK = {"PROCEED": 0, "FLAG": 1, "REFER": 2}  # the strongest action wins
# Referred in pregnancy because their labels say CONTRAINDICATED in pregnancy (isotretinoin is handled
# on its own below, and also referred while breastfeeding). Tazarotene: Avage cream label, section 4.
REFER_IF_PREGNANT = {"tazarotene"}
# Not retinoids. Tacrolimus and triamcinolone labels say to use them in pregnancy only if the benefit justifies
# the risk; spironolactone is Pregnancy Category C (feminization of male fetuses in animal studies)
# Retinol is over the counter and no source was found for a pregnancy rule, so it gets no pregnancy flag.
NO_PREGNANCY_FLAG = {"retinol"}
REVIEW_IF_PREGNANT_OR_NURSING = {"tacrolimus", "triamcinolone acetonide", "spironolactone"}

MESSAGES = {  # DRAFT wording: review before showing to users
    "REFER": "We can't build a routine for this combination. Please talk to your prescriber "
             "or another clinician first.",
    "REFER_NEUTRAL": "Based on your answers, please review your prescriptions with a clinician "
                     "before we build a routine.",
    "FLAG": "A routine is shown below, but please have a clinician review your prescriptions "
            "before you start it.",
}


def check_gate(profile: dict) -> dict:
    status = profile.get("pregnancy_status")
    if status not in STATUSES:
        raise ValueError(f"pregnancy_status must be one of {sorted(STATUSES)}, got {status!r}")

    rules = load_rules()
    retinoids = set(load_members("ingredient_classes.csv", "class")["retinoids"])
    prescribed_retinoids = lambda d: d in rules and d in retinoids and d not in NO_PREGNANCY_FLAG

    action, reasons = "PROCEED", []

    def raise_to(new_action, reason):
        nonlocal action
        reasons.append(reason)
        if RANK[new_action] > RANK[action]:
            action = new_action

    for drug in profile.get("prescriptions", []):
        drug = drug.lower()
        if drug not in rules:
            raise_to("REFER", f"UNKNOWN_PRESCRIPTION: {drug} is not in the rule table")
        elif status in TREATED_AS_PREGNANT and drug == "isotretinoin":
            raise_to("REFER", f"HIGH_RISK_REFERRAL: isotretinoin with pregnancy answer '{status}'")
        elif status == "breastfeeding" and drug == "isotretinoin":  # its label: nursing mothers should not take it
            raise_to("REFER", "HIGH_RISK_REFERRAL: isotretinoin while breastfeeding")
        elif status in TREATED_AS_PREGNANT and drug in REFER_IF_PREGNANT:
            raise_to("REFER", f"HIGH_RISK_REFERRAL: {drug} is contraindicated in pregnancy, pregnancy answer '{status}'")
        elif status in TREATED_AS_PREGNANT and prescribed_retinoids(drug):
            raise_to("FLAG", f"CLINICIAN_REVIEW: {drug} with pregnancy answer '{status}'")
        elif status == "breastfeeding" and prescribed_retinoids(drug):
            raise_to("FLAG", f"CLINICIAN_REVIEW: {drug} while breastfeeding")
        elif status in TREATED_AS_PREGNANT and drug in REVIEW_IF_PREGNANT_OR_NURSING:
            raise_to("FLAG", f"CLINICIAN_REVIEW: {drug} with pregnancy answer '{status}'")
        elif status == "breastfeeding" and drug in REVIEW_IF_PREGNANT_OR_NURSING:
            raise_to("FLAG", f"CLINICIAN_REVIEW: {drug} while breastfeeding")

    if action == "REFER":
        neutral = status == "prefer_not_to_say" and not any(r.startswith("UNKNOWN") for r in reasons)
        message = MESSAGES["REFER_NEUTRAL" if neutral else "REFER"]
    else:
        message = MESSAGES.get(action, "")
    return {"action": action, "reasons": reasons, "message": message}
