"""Find personal data in page text and link every mention of the same thing together.

Detection is offline and rule based, tuned for UK documents: names (titles, a first-name
list, "Name:" style fields, greetings and sign-offs), email addresses, phone numbers,
postal addresses and postcodes, National Insurance and NHS numbers, dates of birth, bank and
card details, vehicle registrations, IP addresses, passport and driving licence numbers.
If spaCy and its small English model are installed, its name finder is used as well.

Each hit gets an entity key. Hits with the same key are the same piece of data (one person,
one phone number, one address), so a decision on one of them can be applied to all of them.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from sarredact.names import COMMON_WORDS, FIRST_NAMES, ORG_WORDS, STOP_WORDS, STREET_SUFFIXES, TITLES

NAME = "Name"
EMAIL = "Email"
PHONE = "Phone"
ADDRESS = "Address"
NI = "NI number"
NHS = "NHS number"
DOB = "Date of birth"
BANK = "Bank details"
CARD = "Card number"
VEHICLE = "Vehicle reg"
IP = "IP address"
IDNUM = "ID number"
OTHER = "Other"
AREA = "Area"

CATEGORIES = [NAME, EMAIL, PHONE, ADDRESS, DOB, NI, NHS, BANK, CARD, IDNUM, VEHICLE, IP, OTHER, AREA]

# priority when two hits overlap and are the same length (lower wins)
_PRIORITY = {EMAIL: 0, ADDRESS: 1, NI: 2, NHS: 2, CARD: 2, BANK: 2, IDNUM: 2, DOB: 3, PHONE: 3,
             VEHICLE: 4, IP: 4, NAME: 5, OTHER: 6}


@dataclass
class Hit:
    page: int
    start: int
    end: int
    category: str
    key: str = ""
    text: str = ""
    person: tuple | None = None   # (first, last) for names, either may be None; first may be an initial
    priority: int = field(default=9, repr=False)


# --------------------------------------------------------------------------- patterns
_DATE = (r"(?:\d{1,2}[/.\-]\d{1,2}[/.\-](?:\d{4}|\d{2})"
         r"|\d{1,2}(?:st|nd|rd|th)?[ \t]+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)[a-z]*\.?,?[ \t]+\d{4}"
         r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)[a-z]*\.?[ \t]+\d{1,2}(?:st|nd|rd|th)?,?[ \t]+\d{4})")

EMAIL_RE = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?<![\w+])(?:\+44[ \t]?(?:\(0\)[ \t]?)?|0044[ \t]?|\(0|0)\d[\d \t\-)]{7,14}\d(?![\d])")
POSTCODE_RE = re.compile(r"\b(?:GIR ?0AA|[A-PR-UWYZ][A-HK-Y]?\d[A-Z\d]?[ \t]?\d[ABD-HJLNP-UW-Z]{2})\b")
_SUFFIX = "|".join(sorted(STREET_SUFFIXES, key=len, reverse=True))
STREET_RE = re.compile(
    r"\b(?:(?:Flat|Apartment|Apt|Unit|Room)[ \t]+\d+[A-Za-z]?,?[ \t]+)?"
    r"\d{1,4}[A-Za-z]?(?:-\d{1,4})?,?[ \t]+(?:[A-Z][a-zA-Z'’\-]+[ \t]+){1,3}(?:" + _SUFFIX + r")\b\.?")
NI_RE = re.compile(r"\b(?!BG|GB|NK|KN|TN|NT|ZZ)[A-CEGHJ-PR-TW-Z][A-CEGHJ-NPR-TW-Z][ \t]?\d{2}[ \t]?\d{2}[ \t]?\d{2}[ \t]?[A-D]\b")
NHS_RE = re.compile(r"(?<![\d+])[1-9]\d{2}[ \-]?\d{3}[ \-]?\d{4}(?!\d)")
DOB_RE = re.compile(r"(?i:\b(?:d\.?o\.?b\.?|date[ \t]+of[ \t]+birth|born(?:[ \t]+on)?)[ \t]*[:\-]?[ \t]*)(" + _DATE + ")")
SORT_RE = re.compile(r"(?i:sort[ \t]*code[ \t]*(?:no\.?|number)?[ \t]*[:\-]?[ \t]*)(\d{2}[ \-]?\d{2}[ \-]?\d{2})\b")
ACCOUNT_RE = re.compile(r"(?i:\b(?:account|acc|a/c)(?:[ \t]*(?:no\.?|number|num))?[ \t]*[:\-]?[ \t]*)(\d{8})\b")
IBAN_RE = re.compile(r"\bGB\d{2}[ \t]?[A-Z]{4}(?:[ \t]?\d{4}){3}[ \t]?\d{2}\b")
CARD_RE = re.compile(r"(?<!\d)[2-6]\d{3}(?:[ \-]?\d{4}){2}[ \-]?\d{1,7}(?!\d)")
VEHICLE_RE = re.compile(r"\b[A-HJ-PR-Y][A-HJ-PR-Y]\d{2}[ \t]?[A-HJ-PR-Z]{3}\b")
IP_RE = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
PASSPORT_RE = re.compile(r"(?i:passport(?:[ \t]*(?:no\.?|number))?[ \t]*[:\-]?[ \t]*)([A-Z0-9]{9})\b")
LICENCE_RE = re.compile(r"\b[A-Z9]{5}\d{6}[A-Z9]{2}\d[A-Z]{2}(?:[ \t]?\d{2})?\b")

LABEL_RE = re.compile(
    r"(?im)\b(full[ \t]+name|name|patient(?:[ \t]+name)?|pupil(?:[ \t]+name)?|student(?:[ \t]+name)?|"
    r"client(?:[ \t]+name)?|employee(?:[ \t]+name)?|customer(?:[ \t]+name)?|witness|signed|signature|"
    r"from|to|cc|bcc|contact|parent|guardian|carer|next[ \t]+of[ \t]+kin|child|surname|forename|"
    r"forenames|first[ \t]+name|last[ \t]+name|family[ \t]+name|given[ \t]+name|staff[ \t]+member|"
    r"officer|author|requested[ \t]+by|completed[ \t]+by|prepared[ \t]+by|attendees?|present)"
    r"[ \t]*[:\-][ \t]*")
GREETING_RE = re.compile(r"\b(?:Dear|Hi|Hello|Morning|Afternoon)[ \t]+")
SIGNOFF_RE = re.compile(r"(?i)\b(?:kind[ \t]+regards|best[ \t]+regards|warm[ \t]+regards|regards|"
                        r"yours[ \t]+sincerely|yours[ \t]+faithfully|many[ \t]+thanks|thanks|best[ \t]+wishes|"
                        r"best)[ \t]*,?[ \t]*\r?\n[ \t]*")
SURNAME_FIRST_RE = re.compile(r"\b([A-Z][a-z'’]+(?:-[A-Z][a-z]+)?|[A-Z]{2,}),[ \t]+([A-Z][a-z]+|[A-Z]{2,})\b")

_TOKEN_RE = re.compile(r"\S+")
_LEAD = "(\"'“‘[<"
_TRAIL = ".,;:!?)\"'”’]>"
_NAME_TOK = re.compile(r"(?:[A-Z][a-z]+|[A-Z]['’][A-Z][a-z]+|Ma?c[A-Z][a-z]+)(?:-[A-Z][a-z]+)?")
_UPPER_TOK = re.compile(r"(?:[A-Z]{2,}|[A-Z]['’][A-Z]+)(?:-[A-Z]+)?")
_INITIAL = re.compile(r"[A-Z]\.?")
_TITLE_SET = {t.lower() for t in TITLES}


# --------------------------------------------------------------------------- checks
def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for d in reversed(digits):
        n = int(d)
        if alt:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
        alt = not alt
    return total % 10 == 0


def _nhs_ok(digits: str) -> bool:
    if len(digits) != 10:
        return False
    s = sum(int(d) * (10 - i) for i, d in enumerate(digits[:9]))
    check = 11 - s % 11
    check = 0 if check == 11 else check
    return check != 10 and check == int(digits[9])


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def phone_key(s: str) -> str | None:
    """A UK phone number as national digits ("07700900123"), or None if it isn't one."""
    s = s.strip()
    d = _digits(s)
    if s.startswith("+44") or d.startswith("0044"):
        d = d[4:] if d.startswith("0044") else d[2:]
        if not d.startswith("0"):   # "+44 (0)..." already has its 0
            d = "0" + d
    if not d.startswith("0") or d.startswith("00") or not 10 <= len(d) <= 11:
        return None
    return d


def _norm(s: str) -> str:
    return re.sub(r"[\s\W_]+", "", s).lower()


# --------------------------------------------------------------------------- per-page finders
def _regex_hits(page: int, text: str) -> list[Hit]:
    hits: list[Hit] = []

    def add(m, cat, key, group=0):
        hits.append(Hit(page, m.start(group), m.end(group), cat, key, m.group(group)))

    for m in EMAIL_RE.finditer(text):
        add(m, EMAIL, "email:" + m.group().lower())
    for m in PHONE_RE.finditer(text):
        s = m.group().rstrip(" \t-")
        if "\n" in s or "\r" in s:
            continue
        k = phone_key(s)
        if k:
            hits.append(Hit(page, m.start(), m.start() + len(s), PHONE, "phone:" + k, s))
    # postal addresses: a numbered street line, carried on to a postcode within three lines
    postcodes = list(POSTCODE_RE.finditer(text))
    for m in STREET_RE.finditer(text):
        end = m.end()
        pc = None
        for p in postcodes:
            gap = text[m.end():p.start()]
            if p.start() >= m.end() and len(gap) <= 120 and gap.count("\n") <= 3:
                pc = p
                break
        if pc:
            end = pc.end()
            key = "addr:" + _norm(pc.group()).upper()
        else:
            line_end = text.find("\n", m.end())
            line_end = len(text) if line_end == -1 else line_end
            tail = text[m.end():line_end]
            # the rest of the line when it continues the address ("..., Leeds")
            if tail.startswith(",") and len(tail) < 60:
                end = m.end() + len(tail.rstrip(" \t\r,."))
            key = "addr:" + _norm(m.group())
        hits.append(Hit(page, m.start(), end, ADDRESS, key, text[m.start():end]))
    for p in postcodes:
        hits.append(Hit(page, p.start(), p.end(), ADDRESS, "addr:" + _norm(p.group()).upper(), p.group()))
    for m in NI_RE.finditer(text):
        add(m, NI, "ni:" + _norm(m.group()))
    for m in NHS_RE.finditer(text):
        if _nhs_ok(_digits(m.group())):
            add(m, NHS, "nhs:" + _digits(m.group()))
    for m in DOB_RE.finditer(text):
        add(m, DOB, "dob:" + _norm(m.group(1)), 1)
    for m in SORT_RE.finditer(text):
        add(m, BANK, "sort:" + _digits(m.group(1)), 1)
    for m in ACCOUNT_RE.finditer(text):
        add(m, BANK, "acct:" + m.group(1), 1)
    for m in IBAN_RE.finditer(text):
        add(m, BANK, "iban:" + _norm(m.group()))
    for m in CARD_RE.finditer(text):
        d = _digits(m.group())
        if 13 <= len(d) <= 19 and _luhn(d):
            add(m, CARD, "card:" + d)
    for m in VEHICLE_RE.finditer(text):
        add(m, VEHICLE, "vrm:" + _norm(m.group()))
    for m in IP_RE.finditer(text):
        add(m, IP, "ip:" + m.group())
    for m in PASSPORT_RE.finditer(text):
        if any(c.isdigit() for c in m.group(1)):
            add(m, IDNUM, "passport:" + m.group(1).upper(), 1)
    for m in LICENCE_RE.finditer(text):
        add(m, IDNUM, "licence:" + _norm(m.group()))
    return hits


def _tokens(text: str):
    """(start, end, core) for each word, punctuation trimmed, plus whether a run of
    name words may carry on past it (no newline before the next word, no trailing comma)."""
    out = []
    for m in _TOKEN_RE.finditer(text):
        s, e = m.start(), m.end()
        while s < e and text[s] in _LEAD:
            s += 1
        core_end = e
        while core_end > s and text[core_end - 1] in _TRAIL:
            core_end -= 1
        core = text[s:core_end]
        if core.endswith(("'s", "’s")):
            core_end -= 2
            core = core[:-2]
        trail = text[core_end:e]
        out.append([s, core_end, core, trail])
    return out


def _is_name_word(core: str) -> bool:
    return bool(_NAME_TOK.fullmatch(core) or _UPPER_TOK.fullmatch(core))


def _cap(core: str) -> str:
    return core[:1].upper() + core[1:].lower() if core.isupper() else core


def _person(page, text, words) -> Hit | None:
    """A Name hit for a list of [start, end, core, trail] words (title already removed)."""
    while words and words[-1][2].lower() in STOP_WORDS:
        words = words[:-1]
    if not words:
        return None
    if any(w[2].lower() in ORG_WORDS for w in words):
        return None
    cores = [w[2].rstrip(".") for w in words]
    if len(words) == 1:
        first, last = None, cores[0]
    else:
        first, last = cores[0], cores[-1]
    if len(last) < 2:
        return None
    start, end = words[0][0], words[-1][1]
    if words[-1][3].startswith(".") and len(words[-1][2]) == 1:
        end += 1  # keep the dot of a trailing initial
    return Hit(page, start, end, NAME, "", text[start:end],
               person=(_cap(first) if first else None, _cap(last)))


def _name_hits(page: int, text: str) -> list[Hit]:
    hits: list[Hit] = []
    toks = _tokens(text)

    # runs of capitalised words on one line
    runs, cur = [], []
    for i, t in enumerate(toks):
        s, e, core, trail = t
        ok = bool(core) and (_is_name_word(core) or _INITIAL.fullmatch(core + trail[:1]) is not None
                             or core.rstrip(".") in TITLES)
        newline_before = cur and "\n" in text[cur[-1][1]:s]
        if not ok or newline_before:
            if cur:
                runs.append(cur)
            cur = [t] if ok else []
        else:
            cur.append(t)
        if cur and trail and trail[0] in ",;:!?)\"”>" :
            runs.append(cur)
            cur = []
        elif cur and trail.startswith(".") and not _INITIAL.fullmatch(core) and core.rstrip(".") not in TITLES:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)

    for run in runs:
        i = 0
        while i < len(run):
            core = run[i][2].rstrip(".")
            if core in TITLES and i + 1 < len(run):
                j = i + 1
                words = []
                while j < len(run) and len(words) < 3 and run[j][2].rstrip(".") not in TITLES:
                    if run[j][2].lower() in STOP_WORDS and not _INITIAL.fullmatch(run[j][2]):
                        break
                    words.append(run[j])
                    j += 1
                h = _person(page, text, words) if words else None
                if h:
                    hits.append(h)
                i = max(j, i + 1)
                continue
            low = core.lower()
            if low in FIRST_NAMES and _NAME_TOK.fullmatch(core) or (core.isupper() and low in FIRST_NAMES):
                j = i + 1
                words = [run[i]]
                while j < len(run) and len(words) < 4:
                    c = run[j][2]
                    if c.rstrip(".") in TITLES or (c.lower() in STOP_WORDS and not _INITIAL.fullmatch(c)):
                        break
                    words.append(run[j])
                    j += 1
                # need a surname: a full word after the first name
                if len(words) >= 2 and len(words[-1][2].rstrip(".")) >= 2:
                    h = _person(page, text, words)
                    if h:
                        hits.append(h)
                    i = j
                    continue
            i += 1

    def words_after(pos: int, limit: int = 4):
        """Capitalised words on the same line starting at pos."""
        words = []
        for t in toks:
            if t[0] < pos:
                continue
            if "\n" in text[pos:t[0]] or not _is_name_word(t[2]) and not _INITIAL.fullmatch(t[2]):
                break
            if t[2].lower() in STOP_WORDS and not _INITIAL.fullmatch(t[2]):
                break
            words.append(t)
            pos = t[1]
            if len(words) >= limit or (t[3] and t[3][0] in ",;:<(\""):
                break
        return words

    for m in LABEL_RE.finditer(text):
        label = m.group(1).lower()
        words = words_after(m.end())
        if not words:
            continue
        h = _person(page, text, words)
        if h:
            if label in ("forename", "forenames", "first name", "given name") and len(words) == 1:
                h.person = (h.person[1], None)
            hits.append(h)
    for m in GREETING_RE.finditer(text):
        words = words_after(m.end(), 3)
        if words and words[0][2].rstrip(".") not in TITLES:
            h = _person(page, text, words)
            if h:
                if len(words) == 1:
                    h.person = (h.person[1], None)  # "Dear John": a first name
                hits.append(h)
    for m in SIGNOFF_RE.finditer(text):
        words = words_after(m.end(), 3)
        if words:
            h = _person(page, text, words)
            if h:
                if len(words) == 1:
                    h.person = (h.person[1], None)
                hits.append(h)
    for m in SURNAME_FIRST_RE.finditer(text):
        last, first = m.group(1), m.group(2)
        line_start = text.rfind("\n", 0, m.start()) + 1
        prefix = text[line_start:m.start()].strip()
        if prefix and not prefix.endswith((":", ";")):
            continue  # "Smith, John" only at the start of a line or after "From:" etc.
        if first.lower() in FIRST_NAMES and last.lower() not in STOP_WORDS and last.lower() not in FIRST_NAMES:
            hits.append(Hit(page, m.start(), m.end(), NAME, "", m.group(), person=(_cap(first), _cap(last))))
    return hits


_nlp = None


def _spacy_hits(page: int, text: str) -> list[Hit]:
    """Names found by spaCy's English model, when it is installed (optional)."""
    global _nlp
    if _nlp is False:
        return []
    if _nlp is None:
        try:
            import spacy
            _nlp = spacy.load("en_core_web_sm", disable=["lemmatizer"])
        except Exception:
            _nlp = False
            return []
    hits = []
    for ent in _nlp(text).ents:
        if ent.label_ != "PERSON" or "\n" in ent.text:
            continue
        words = [[ent.start_char + m.start(), ent.start_char + m.end(), m.group(), ""]
                 for m in _TOKEN_RE.finditer(ent.text)]
        words = [w for w in words if _is_name_word(w[2].rstrip(".,")) or _INITIAL.fullmatch(w[2])]
        if words and words[0][2].rstrip(".") in TITLES:
            words = words[1:]
        h = _person(page, text, words) if words else None
        if h:
            hits.append(h)
    return hits


# --------------------------------------------------------------------------- linking
def _resolve(hits: list[Hit]) -> list[Hit]:
    """Drop hits overlapping a longer (or higher priority) hit on the same page."""
    for h in hits:
        h.priority = _PRIORITY.get(h.category, 9)
    hits.sort(key=lambda h: (h.page, -(h.end - h.start), h.priority, h.start))
    taken: dict[int, list[tuple[int, int]]] = defaultdict(list)
    out = []
    for h in hits:
        spans = taken[h.page]
        if any(h.start < e and s < h.end for s, e in spans):
            continue
        spans.append((h.start, h.end))
        out.append(h)
    out.sort(key=lambda h: (h.page, h.start))
    return out


class _People:
    """Groups name mentions into people."""

    def __init__(self):
        self.full: dict[tuple[str, str], str] = {}   # (first, last) -> person key
        self.by_token: dict[str, set[str]] = defaultdict(set)
        self.labels: dict[str, str] = {}

    def add_full(self, first: str, last: str) -> str:
        k = (first.lower(), last.lower())
        if k not in self.full:
            key = f"person:{k[0]} {k[1]}"
            self.full[k] = key
            self.labels[key] = f"{first} {last}"
            self.by_token[k[0]].add(key)
            self.by_token[k[1]].add(key)
        return self.full[k]

    def match_initial(self, initial: str, last: str) -> str:
        cands = {key for (f, l), key in self.full.items() if l == last.lower() and f[:1] == initial[:1].lower()}
        if len(cands) == 1:
            return cands.pop()
        key = f"person:{initial[:1].lower()}. {last.lower()}"
        self.labels.setdefault(key, f"{initial[:1]}. {last}")
        return key

    def match_single(self, token: str) -> str:
        cands = self.by_token.get(token.lower(), set())
        if len(cands) == 1:
            return next(iter(cands))
        key = f"person:{token.lower()}" if not cands else f"person:?{token.lower()}"
        self.labels.setdefault(key, token if not cands else f"{token} (more than one person)")
        return key


def _link_people(hits: list[Hit], texts: list[str]) -> list[Hit]:
    people = _People()
    names = [h for h in hits if h.category == NAME]
    for h in names:
        first, last = h.person
        if first and last and len(first.rstrip(".")) > 1:
            h.key = people.add_full(first, last)
    for h in names:
        if h.key:
            continue
        first, last = h.person
        if first and last:
            h.key = people.match_initial(first, last)
        else:
            h.key = people.match_single(first or last)

    # every other capitalised occurrence of a known person's first name or surname
    covered = defaultdict(list)
    for h in hits:
        covered[h.page].append((h.start, h.end))
    extra = []
    tokens = {t for t, keys in people.by_token.items()
              if len(t) >= 3 and t not in COMMON_WORDS and t not in STOP_WORDS}
    if tokens:
        pat = re.compile(r"\b(" + "|".join(re.escape(t) for t in sorted(tokens, key=len, reverse=True)) +
                         r")(?:['’]s)?\b", re.IGNORECASE)
        for page, text in enumerate(texts):
            for m in pat.finditer(text):
                word = m.group(1)
                if not (word[0].isupper() and (word[1:].islower() or word.isupper() or _NAME_TOK.fullmatch(word))):
                    continue
                s, e = m.start(1), m.end(1)
                if any(s < ce and cs < e for cs, ce in covered[page]):
                    continue
                if text[e:e + 1] == "@" or text[max(0, s - 1):s] in ("@", ".", "/"):
                    continue
                key = people.match_single(word)
                extra.append(Hit(page, s, e, NAME, key, word, person=(None, _cap(word))))
                covered[page].append((s, e))
    hits = hits + extra

    # email addresses made from a known person's name belong to that person
    for h in hits:
        if h.category != EMAIL:
            continue
        local = h.text.split("@")[0].lower()
        parts = set(p for p in re.split(r"[._\-+0-9']+", local) if p)
        cands = set()
        for (f, l), key in people.full.items():
            if (f in parts and l in parts) or local in (f + l, f[0] + l, f[0] + "." + l, l + f, l + "." + f, l + f[0]):
                cands.add(key)
        if len(cands) == 1:
            h.key = cands.pop()
    hits.sort(key=lambda h: (h.page, h.start))
    return hits, people.labels


def find(texts: list[str], progress=None, cancelled=None, use_spacy: bool = True):
    """Detect personal data in each page's text.

    Returns (hits, labels): hits with entity keys, and a readable label for each person key.
    """
    hits: list[Hit] = []
    for page, text in enumerate(texts):
        if cancelled and cancelled():
            from sarredact.pdfdoc import Cancelled
            raise Cancelled()
        hits += _regex_hits(page, text)
        hits += _name_hits(page, text)
        if use_spacy:
            hits += _spacy_hits(page, text)
        if progress:
            progress(page + 1, len(texts))
    hits = _resolve(hits)
    return _link_people(hits, texts)
