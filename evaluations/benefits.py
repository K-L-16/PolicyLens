"""Synthetic retrieval fixtures. Clause names label evidence and never enter model input."""

PLANS = [
    "Alder",
    "Beacon",
    "Cove",
    "Delta",
    "Elm",
    "Finch",
    "Grove",
    "Harbour",
    "Iris",
    "Juniper",
    "Kestrel",
    "Lagoon",
    "Meadow",
    "North",
    "Orchid",
    "Prairie",
    "Quartz",
    "Reed",
    "Summit",
    "Trail",
    "Upland",
    "Vale",
    "West",
    "Yarrow",
    "Zephyr",
    "Brook",
    "Cliff",
    "Drift",
    "Ember",
    "Flint",
    "Glade",
    "Haven",
]


def code(i):
    return f"PX-{4820 + i}"


def schedule(i):
    """Fictional English schedules with deliberately similar clauses."""
    base = 100 + (i * 37 % 13) * 10
    days = 60 + 10 * (i % 8)
    pct = 50 + 5 * (i % 9)
    waiting = 1 + i % 6
    return {
        "deductible": f"Annual health deductible for an individual: CAD {base}.",
        "family": f"Annual health deductible for a family: CAD {base * 2}.",
        "drug": f"Prescription drug deductible: CAD {base // 2} per year.",
        "employee": f"Annual dental benefit limit for the employee: CAD {base * 10}.",
        "child": f"Annual dental benefit limit for each dependent child: CAD {base * 8}.",
        "fillings": f"Basic dental care including fillings: {pct}% reimbursement.",
        "crowns": f"Major dental care including crowns: {pct - 15}% reimbursement.",
        "dental_wait": f"Major dental procedures have a waiting period of {waiting} months.",
        "cleaning": f"Routine dental cleaning is allowed every {waiting + 5} months.",
        "orthodontics": "Orthodontics is excluded for all members."
        if i % 2 == 0
        else f"Orthodontics is covered at {pct - 20}% for all members.",
        "cosmetic": "Dental procedures solely for cosmetic purposes are excluded.",
        "vision": f"Prescription glasses and contact lenses: CAD {base * 2} every two years.",
        "exam": f"Routine eye examination allowance: CAD {base} every two years.",
        "laser": "Laser vision correction is excluded."
        if i % 2 == 0
        else f"Laser vision correction is eligible up to CAD {base * 4}.",
        "physio": f"Physiotherapy annual maximum: CAD {base * 6}.",
        "visit": f"Physiotherapy per-visit limit: CAD {base // 2}.",
        "massage": f"Registered massage therapy annual maximum: CAD {base * 3}.",
        "chiro": f"Chiropractic treatment annual maximum: CAD {base * 4}.",
        "mental": f"Psychologist consultations: CAD {base * 7} per calendar year.",
        "hearing": f"Hearing aids: CAD {base * 5} every three years.",
        "ambulance": f"Ground ambulance transport: CAD {base * 3} per emergency.",
        "air": "Emergency air ambulance requires prior authorization.",
        "travel": f"Emergency medical expenses abroad are eligible for the first {waiting + 20} days of each trip.",
        "travel_file": f"Submit travel claims within {days + 30} days of returning.",
        "travel_wait": f"Travel coverage starts after a waiting period of {waiting} days.",
        "cancel": "Trip cancellation expenses are excluded.",
        "claim": f"File a dental claim within {days} days of treatment.",
        "receipt": "A dental claim requires an itemized receipt showing the date of service.",
        "appeal": f"Appeal a denied claim within {days // 2} days of the decision.",
        "enrol": f"Enrol a newborn within {waiting + 28} days of birth.",
        "spouse": f"Enrol a spouse within {waiting + 30} days of marriage.",
        "student": f"Full-time students can remain dependants until age {23 + i % 4}.",
        "generic": f"Generic prescription drugs are reimbursed at {pct}%.",
        "brand": f"Brand name prescription drugs are reimbursed at {pct - 20}%.",
        "dispensing": f"Pharmacy dispensing fee limit: CAD {8 + i % 5} per prescription.",
        "hospital": f"Semi-private hospital room allowance: CAD {base * 2} per night.",
        "nursing": f"Home nursing: CAD {base * 12} per year.",
        "orthotics": f"Custom foot orthotics: CAD {base * 2} per year.",
        "braces": f"Medically necessary knee braces: CAD {base * 3} per year.",
        "wheelchair": f"Wheelchair rental: CAD {base} per month.",
    }


# Opener, development wording, held-out wording, labelled clause(s).
FOLLOWUPS = [
    (
        "I need a physiotherapist.",
        "What is my annual cap?",
        "How much is available for the entire year?",
        "physio",
    ),
    (
        "My dentist recommended a crown.",
        "What portion is reimbursed?",
        "What share of that bill can I get back?",
        "crowns",
    ),
    (
        "I want a semi-private room in hospital.",
        "What is the nightly limit?",
        "How much will they pay each night?",
        "hospital",
    ),
    (
        "I have to rent a wheelchair.",
        "What is the monthly allowance?",
        "How much can I spend per month?",
        "wheelchair",
    ),
    (
        "My dental claim was denied.",
        "When must I appeal?",
        "How long do I have to challenge the decision?",
        "appeal",
    ),
    (
        "I need glasses.",
        "What is the limit?",
        "How often can I replace them and for how much?",
        "vision",
    ),
    (
        "I am getting married.",
        "When can I enrol my spouse?",
        "How soon must I register my new spouse?",
        "spouse",
    ),
    (
        "I have a prescription for a generic medication.",
        "What percentage is covered?",
        "What fraction will be paid back?",
        "generic",
    ),
]
SEMANTIC = [
    (
        "What is the family deductible?",
        "How much must the household pay before health benefits kick in?",
        "family",
    ),
    (
        "Can I have my teeth cleaned twice a year?",
        "How far apart must my dental cleanings be?",
        "cleaning",
    ),
    (
        "How often can I replace hearing aids?",
        "When will the plan pay for a new pair of hearing aids?",
        "hearing",
    ),
    (
        "Do I need approval for an air ambulance?",
        "Can I be flown to hospital without clearing it first?",
        "air",
    ),
    (
        "Is a cavity repair reimbursed?",
        "How much do they pay to fill a cavity?",
        "fillings",
    ),
    (
        "Can I claim a cancelled trip?",
        "If my holiday is called off, can I recover the cost?",
        "cancel",
    ),
    (
        "How do I register a new baby in time?",
        "After giving birth how long do I have to add my baby?",
        "enrol",
    ),
    (
        "What is my single health deductible?",
        "What is the yearly out-of-pocket threshold for one person's health coverage?",
        "deductible",
    ),
]
MULTI = [
    (
        "Compare annual dental limits for staff and children.",
        "Does my child get the same yearly dental cap as I do as an employee?",
        "employee",
        "child",
    ),
    (
        "Give both physiotherapy limits.",
        "For physical therapy, what can I spend per appointment and per year?",
        "physio",
        "visit",
    ),
    (
        "What is needed to file a dental claim and by when?",
        "What proof must I send for dental reimbursement and how many days do I have?",
        "receipt",
        "claim",
    ),
    (
        "Compare eye exams with prescription glasses.",
        "List both the eye test benefit and the allowance for corrective lenses.",
        "exam",
        "vision",
    ),
    (
        "Compare brand name and generic prescriptions.",
        "How does the refund rate change if I choose a branded drug over a generic?",
        "brand",
        "generic",
    ),
    (
        "Compare dental filling and crown coverage.",
        "What percentage is paid for a cavity filling versus a crown?",
        "fillings",
        "crowns",
    ),
    (
        "Compare ground and air ambulance rules.",
        "What is the road ambulance cap and must a medical flight be approved?",
        "ambulance",
        "air",
    ),
    (
        "Give trip duration and travel claim deadlines.",
        "How long am I insured abroad and when must I file after returning?",
        "travel",
        "travel_file",
    ),
]
IDENTIFIERS = [
    ("eye exam allowance", "exam"),
    ("dental filing deadline", "claim"),
    ("dispensing fee ceiling", "dispensing"),
    ("psychologist benefit", "mental"),
    ("custom foot orthotics", "orthotics"),
    ("major dental waiting period", "dental_wait"),
    ("student age limit", "student"),
    ("prescription deductible", "drug"),
]
COMPARISONS = [
    ("orthodontic treatment", "orthodontics"),
    ("laser vision correction", "laser"),
    ("emergency cover duration abroad", "travel"),
    ("employee dental maximum", "employee"),
    ("orthodontics", "orthodontics"),
    ("laser eye surgery", "laser"),
    ("yearly massage allowance", "massage"),
    ("knee brace benefit", "braces"),
]


def fixtures(split):
    if split not in ("dev", "test"):
        raise ValueError("Choose dev or test")
    held = split == "test"
    docs, cases = {}, []
    for i in range(8, 32) if held else range(8):
        plan = PLANS[i]
        for key, clause in schedule(i).items():
            docs[f"{plan}:{key}"] = f"{plan} {code(i)} | {clause}"

        def add(kind, question, labels, previous="", scope=None):
            cases.append(
                {
                    "id": f"{next(iter(labels))}-{kind}",
                    "kind": kind,
                    "question": question,
                    "previous": previous,
                    "documents": scope or list(labels),
                    "gold": [
                        f"{name}:{key}" for name, keys in labels.items() for key in keys
                    ],
                }
            )

        j = i % 8
        a, b, key = SEMANTIC[j]
        add("semantic", f"{plan} — {b if held else a}", {plan: [key]})
        prev, a, b, key = FOLLOWUPS[j]
        add("followup", b if held else a, {plan: [key]}, previous=f"{plan} — {prev}")
        a, b, x, y = MULTI[j]
        add("multi", f"{plan} — {b if held else a}", {plan: [x, y]})
        topic, key = IDENTIFIERS[j]
        q = (
            f"Under {code(i)}, what terms apply to the {topic}?"
            if held
            else f"Find the {topic} for {code(i)}."
        )
        start = i - i % 4
        add("identifier", q, {plan: [key]}, scope=PLANS[start : start + 4])
        other = PLANS[i + 1 if i % 4 < 3 else start]
        topic, key = COMPARISONS[j]
        q = (
            f"How do {plan} and {other} differ on {topic}?"
            if held
            else f"Compare {topic} under {plan} and {other}."
        )
        add("comparison", q, {plan: [key], other: [key]})
    return docs, cases
