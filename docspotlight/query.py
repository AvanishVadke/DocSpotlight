"""Turn what a person types into a search: words, "phrases", synonyms, relative dates."""
from __future__ import annotations
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

STOPWORDS = set("""a an and are as at be been but by can could did do does find for from had has have how i if in into is it its
me my of on or our please search show that the their them then there these they this to was we were what when where which who
whose why will with would you your document documents file files letter paper papers about where's whats
before after made said mention mentioned somewhere some any one saw seen remember remembered got get""".split())

# Small, hand-made synonym families. Easy to extend.
_FAMILIES = [
    "flat apartment apartments condo",
    "lawyer advocate attorney solicitor counsel",
    "payment transaction paid payments remittance",
    "purchase acquisition buy bought acquire",
    "agreement contract deed",
    "builder developer",
    "bill invoice receipt",
    "salary payslip wages",
    "loan mortgage",
    "house home property",
    "car vehicle",
    "doctor physician",
    "tax taxes",
    "bank banking",
]
SYNONYMS: dict[str, list[str]] = {}
for fam in _FAMILIES:
    words = fam.split()
    for w in words:
        SYNONYMS[w] = [x for x in words if x != w]


def synonyms_for(term: str) -> list[str]:
    if term in SYNONYMS:
        return SYNONYMS[term]
    if term.endswith("s") and term[:-1] in SYNONYMS:
        return SYNONYMS[term[:-1]]
    return []


@dataclass
class Parsed:
    terms: list[str] = field(default_factory=list)      # single words, stop-words removed
    phrases: list[str] = field(default_factory=list)    # "quoted phrases"
    date_from: float | None = None
    date_to: float | None = None
    date_label: str = ""

    @property
    def empty(self) -> bool:
        return not self.terms and not self.phrases


def _date_range(word: str, now: datetime):
    start_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if word == "today":
        return start_today, now
    if word == "yesterday":
        return start_today - timedelta(days=1), start_today
    if word == "this week":
        return start_today - timedelta(days=start_today.weekday()), now
    if word == "last week":
        s = start_today - timedelta(days=start_today.weekday() + 7)
        return s, s + timedelta(days=7)
    if word == "this month":
        return start_today.replace(day=1), now
    if word == "last month":
        first = start_today.replace(day=1)
        prev = (first - timedelta(days=1)).replace(day=1)
        return prev, first
    if word == "this year":
        return start_today.replace(month=1, day=1), now
    if word == "last year":
        return start_today.replace(year=now.year - 1, month=1, day=1), start_today.replace(month=1, day=1)
    return None


_DATE_RE = re.compile(r"\b(today|yesterday|this week|last week|this month|last month|this year|last year)\b", re.I)


def parse(q: str, now: datetime | None = None) -> Parsed:
    now = now or datetime.now()
    p = Parsed()
    q = q.strip()
    m = _DATE_RE.search(q)
    if m:
        rng = _date_range(m.group(1).lower(), now)
        if rng:
            p.date_from, p.date_to = rng[0].timestamp(), rng[1].timestamp()
            p.date_label = m.group(1).lower()
            q = (q[:m.start()] + " " + q[m.end():]).strip()
    for m in re.finditer(r'"([^"]+)"', q):
        ph = " ".join(re.findall(r"\w+", m.group(1).lower()))
        if ph:
            p.phrases.append(ph)
    rest = re.sub(r'"[^"]*"', " ", q)
    words = re.findall(r"\w+", rest.lower())
    kept = [w for w in words if w not in STOPWORDS]
    p.terms = kept if kept else ([] if p.phrases else words)
    return p


def _quote(w: str) -> str:
    return '"' + w.replace('"', '""') + '"'


def _alts(term: str) -> list[str]:
    out = [_quote(term) + ("*" if len(term) >= 2 else "")]
    for s in synonyms_for(term):
        out.append(_quote(s) + "*")
    return out


def fts_and(p: Parsed) -> str:
    parts = [_quote(ph) for ph in p.phrases]
    parts += ["(" + " OR ".join(_alts(t)) + ")" for t in p.terms]
    return " AND ".join(parts)


def fts_or(p: Parsed) -> str:
    parts = [_quote(ph) for ph in p.phrases]
    for t in p.terms:
        parts += _alts(t)
    return " OR ".join(parts)
