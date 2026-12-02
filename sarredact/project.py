"""A review in progress: the personal data found in one PDF and what to do with each piece.

Every item belongs to an entity (one person, one phone number, one address...). Keeping
or redacting an entity applies to all of its items at once, which is how one decision
on the requester's name, for example, is carried through the whole document.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from sarredact import detect
from sarredact.pdfdoc import PageText, Rect

SIDECAR_SUFFIX = ".sarredact.json"


@dataclass
class Item:
    id: int
    page: int
    category: str
    entity: str
    text: str
    rects: list[Rect]
    redact: bool = True
    start: int = -1          # character range in the page text, -1 for drawn areas
    end: int = -1
    source: str = "auto"     # "auto" (found by detection) or "manual" (added by the user)


@dataclass
class Entity:
    key: str
    category: str
    label: str


@dataclass
class Project:
    pdf_path: str
    pdf_size: int
    page_sizes: list[tuple[float, float]]
    analysed: bool = False
    items: list[Item] = field(default_factory=list)
    entities: dict[str, Entity] = field(default_factory=dict)
    next_id: int = 1

    # -- persistence ------------------------------------------------------------------
    @staticmethod
    def sidecar_path(pdf_path: str) -> Path:
        return Path(str(pdf_path) + SIDECAR_SUFFIX)

    def save(self) -> Path:
        path = self.sidecar_path(self.pdf_path)
        data = {
            "format": 1,
            "pdf_size": self.pdf_size,
            "page_sizes": self.page_sizes,
            "analysed": self.analysed,
            "next_id": self.next_id,
            "entities": [asdict(e) for e in self.entities.values()],
            "items": [asdict(i) for i in self.items],
        }
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
        return path

    @classmethod
    def load(cls, sidecar: Path, pdf_path: str) -> "Project":
        d = json.loads(Path(sidecar).read_text(encoding="utf-8"))
        p = cls(pdf_path=pdf_path, pdf_size=d["pdf_size"],
                page_sizes=[tuple(s) for s in d["page_sizes"]], analysed=d["analysed"],
                next_id=d["next_id"])
        p.entities = {e["key"]: Entity(**e) for e in d["entities"]}
        p.items = [Item(**{**i, "rects": [tuple(r) for r in i["rects"]]}) for i in d["items"]]
        return p

    # -- queries ----------------------------------------------------------------------
    @property
    def page_count(self) -> int:
        return len(self.page_sizes)

    def item(self, item_id: int) -> Item | None:
        return next((i for i in self.items if i.id == item_id), None)

    def items_on(self, page: int) -> list[Item]:
        return [i for i in self.items if i.page == page]

    def entity_items(self, key: str) -> list[Item]:
        return [i for i in self.items if i.entity == key]

    def entity_state(self, key: str) -> str:
        """"redact", "keep" or "mixed"."""
        states = {i.redact for i in self.entity_items(key)}
        return "mixed" if len(states) > 1 else ("redact" if states != {False} else "keep")

    def redaction_rects(self, page: int) -> list[Rect]:
        return [r for i in self.items if i.page == page and i.redact for r in i.rects]

    def counts(self) -> tuple[int, int]:
        red = sum(1 for i in self.items if i.redact)
        return red, len(self.items) - red

    # -- decisions --------------------------------------------------------------------
    def set_entity(self, key: str, redact: bool) -> int:
        """Keep or redact every item of an entity; returns how many items changed."""
        n = 0
        for i in self.entity_items(key):
            if i.redact != redact:
                i.redact = redact
                n += 1
        return n

    # -- building ---------------------------------------------------------------------
    def _new_item(self, **kw) -> Item:
        item = Item(id=self.next_id, **kw)
        self.next_id += 1
        self.items.append(item)
        return item

    def apply_detection(self, hits, labels: dict[str, str], texts: list[PageText]) -> None:
        """Replace automatically found items with a fresh detection run.

        Decisions already taken are carried over: if an entity was kept before, it stays kept.
        """
        kept = {k for k in self.entities if self.entity_state(k) == "keep"}
        self.items = [i for i in self.items if i.source == "manual"]
        manual_keys = {i.entity for i in self.items}
        self.entities = {k: e for k, e in self.entities.items() if k in manual_keys}
        for h in hits:
            rects = texts[h.page].rects(h.start, h.end)
            if not rects:
                continue
            if h.key not in self.entities:
                label = labels.get(h.key) or " ".join(h.text.split())
                self.entities[h.key] = Entity(h.key, h.category, label)
            self._new_item(page=h.page, category=h.category, entity=h.key, text=h.text, rects=rects,
                           redact=h.key not in kept, start=h.start, end=h.end)
        self.analysed = True

    def add_text(self, page: int, start: int, end: int, texts: list[PageText]) -> tuple[Entity, int]:
        """The user marked some text for redaction: redact it and every other place the
        same words appear. Returns the entity and how many places were redacted."""
        phrase = " ".join(texts[page].text[start:end].split())
        key = "manual:" + phrase.lower()
        ent = self.entities.get(key) or Entity(key, detect.OTHER, phrase)
        self.entities[key] = ent
        pat = re.compile(r"(?<!\w)" + r"\s+".join(re.escape(w) for w in phrase.split()) + r"(?!\w)",
                         re.IGNORECASE)
        n = 0
        for pg, pt in enumerate(texts):
            for m in pat.finditer(pt.text):
                if any(i.page == pg and i.start < m.end() and m.start() < i.end and i.entity == key
                       for i in self.items):
                    continue
                rects = pt.rects(m.start(), m.end())
                if rects:
                    self._new_item(page=pg, category=detect.OTHER, entity=key, text=m.group(),
                                   rects=rects, start=m.start(), end=m.end(), source="manual")
                    n += 1
        self.set_entity(key, True)
        return ent, n

    def add_area(self, page: int, rect: Rect) -> Item:
        """A drawn box with no text under it (a signature, a photo, a scanned page)."""
        key = f"area:{self.next_id}"
        self.entities[key] = Entity(key, detect.AREA, f"Area on page {page + 1}")
        return self._new_item(page=page, category=detect.AREA, entity=key, text="", rects=[rect],
                              source="manual")

    def delete_entity(self, key: str) -> None:
        self.items = [i for i in self.items if i.entity != key]
        self.entities.pop(key, None)
