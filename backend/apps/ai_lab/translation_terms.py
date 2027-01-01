"""Versioned general Persian medical translation guide (EN -> FA).

This is a domain termbase and fidelity contract, not a per-question phrase
patch. It names the high-risk status/qualifier distinctions that occur across
clinical sources so the writer translates meaning instead of literal words.
"""

VERSION = "1"

GUIDE = """TRANSLATION GUIDE (general, apply to every answer):
- Translate meaning, not word-for-word; preserve negation, uncertainty, comparisons, timing, conditions and quantifiers.
- Status terms: stable=«پایدار»؛ unstable=«ناپایدار»؛ persistent/remain=«همچنان/مداوم» (never «پایدار» for unstable).
- «despite X» and «following X» must keep X: «با وجود X» / «پس از X».
- Translate every section heading accurately and completely; write each group heading once, not before every bullet.
- Use standard Persian clinical wording; never invent contradictory adjective pairs or a meta explanation about retrieval/tools.
- Keep drug names in Latin letters exactly as evidence; keep original paragraph citations.
- Dose attribution: every dose, frequency or duration must be attached to its own drug name in the same sentence. Never emit an unlabeled dose quotation or put several different drugs' doses under one class-level bullet; use a separate bullet per drug when their doses differ.
- If a quoted phrase contains only a dose (for example "500 mg twice daily"), write the matching drug name immediately before it from the same cited paragraph; never invent an attribution.
- Source tables (dosing/regimen tables) are valid cited evidence. For a regimen, treatment or dosing question, enumerate every documented regimen from the table with its component drugs, doses, frequency and duration; never stop at regimen names or categories, and never say a dose is unavailable when the table contains it.
"""
