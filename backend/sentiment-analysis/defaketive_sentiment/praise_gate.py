"""Independent praise check for hazard detection (no trained sentiment model).

The learned defect model may ADD a flag the keywords missed, and the learned
quality label may be added, only when the sentence is not praise. Before
independent-praise-gate-1 that question went to the XLM-R sentiment model, so
hazard flags depended on it. Here it is answered by rules: the VADER + Taglish
lexicon reader (a private copy, with a few review praise words it lacks) and
three vetoes. Because the gate can only block a flag, a sentence counts as
praise only when it is plainly so:

* the rule reader reads it as positive;
* it has no contrast ("pero", "kaso", "but", "only because" ...), where the
  complaint usually follows the praise;
* it has no negated statement ("di ko siya recommend", "won't plug"), except a
  negated problem ("walang problema", "no issues"), which is itself praise.

The shared sentiment lexicon and the XLM-R label are never changed.
"""
from __future__ import annotations

import re
from typing import Callable

REVISION = "independent-praise-gate-1"

# Praise words in English reviews the VADER lexicon scores 0. Private to this gate.
EXTRA_PRAISE = {
    "commendable": 2.0, "sturdy": 1.6, "durable": 1.6, "solid": 1.3, "worth": 1.5,
    "sulit": 2.2, "legit": 1.8, "goods": 1.5, "panalo": 2.2,
    # complaint words it scores 0
    "junk": -2.2, "basura": -2.2, "refurbished": -1.2, "palpak": -2.0,
}
CONTRAST = re.compile(
    r"(?<!\w)(?:pero|peru|kaso|kaso\s+lang|kaya\s+lang|kaya\s+nga\s+lang|ngunit|subalit|kaso\s+nga|"
    r"but|however|although|though|except|unfortunately|sadly|only\s+because|sayang)(?!\w)",
    re.IGNORECASE,
)
NEGATION = re.compile(
    r"(?<!\w)(?:di|hindi|hinde|hnd|indi|wala|walang|wla|wlang|ayaw|ayoko|huwag|wag|"
    r"not|no|never|nothing|won'?t|wont|doesn'?t|doesnt|don'?t|dont|didn'?t|didnt|"
    r"isn'?t|isnt|can'?t|cant|cannot|couldn'?t|wasn'?t|aren'?t)(?!\w)",
    re.IGNORECASE,
)
# A negated PROBLEM is praise ("walang problema", "no issues", "hindi nasira").
NEGATED_PROBLEM = re.compile(
    r"(?<!\w)(?:wala(?:ng)?|wla(?:ng)?|no|never|without|hindi|di|not)\s+(?:(?:naman|po|pa|man|any|a|had\s+an?y?|"
    r"kahit\s+anong|ako|kami|ever)\s+){0,3}"
    r"(?:problema|problem|problems|issue|issues|defect|defects|sira|nasira|damage|damaged|complaint|complaints|"
    r"reklamo|hassle|lag|delay|scratch|scratches|gasgas|regrets?|disappoint\w*|bad|masama|pangit|panget|"
    r"maingay|noisy|noise|ingay|usok|smoke|amoy|smell|umiinit|overheat\w*|sunog)(?!\w)",
    re.IGNORECASE,
)
# Plain functional praise the lexicon scores 0. Kept narrow on purpose: a bare
# "fast"/"mabilis" is not praise ("drains fast", "mabilis malowbat").
PLAIN_PRAISE = re.compile(
    r"(?<!\w)(?:charges?|charging|nagcha-?charge)\s+(?:\w+\s+){0,3}(?:quickly|fast)(?!\w)|"
    r"(?<!\w)(?:mabilis|bilis)\s+(?:mag|ma)[\s-]?(?:charge|full|ful)(?!\w)",
    re.IGNORECASE,
)


def make_reader() -> Callable[[str], str]:
    """A sentence reader returning "positive" for plain praise, else "neutral"."""
    from .model import DefaketiveSentimentModel

    rules = DefaketiveSentimentModel(use_trained=False)
    rules.analyzer.lexicon.update(EXTRA_PRAISE)

    def read(text: str) -> str:
        raw = str(text or "")
        if CONTRAST.search(raw):
            return "neutral"
        unhedged = NEGATED_PROBLEM.sub(" ", raw)
        if NEGATION.search(unhedged):
            return "neutral"
        if NEGATED_PROBLEM.search(raw) or PLAIN_PRAISE.search(raw):
            return "positive"
        # VADER only looks up a word whose trailing punctuation it can strip
        # ("junk.." is never scored), so punctuation trailing a word is split
        # off first. Emoticons such as ":(" are not attached to a word and stay.
        spaced = re.sub(r"(?<=\w)[.,;!?]+", " ", raw)
        return "positive" if rules.analyze(spaced)["label"] == "positive" else "neutral"

    read.revision = REVISION  # type: ignore[attr-defined]
    return read
