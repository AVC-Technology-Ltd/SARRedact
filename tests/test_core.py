import json

import pypdfium2 as pdfium
import pytest

from sarredact import detect
from sarredact.export import export, log_paths
from sarredact.pdfdoc import PdfFile
from sarredact.project import Project
from sarredact.sample import build


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    path = tmp_path_factory.mktemp("pdf") / "bundle.pdf"
    build(str(path))
    pdf = PdfFile(str(path))
    texts = [pdf.text(i) for i in range(len(pdf))]
    project = Project(pdf_path=str(path), pdf_size=path.stat().st_size, page_sizes=list(pdf.sizes))
    hits, labels = detect.find([t.text for t in texts], use_spacy=False)
    project.apply_detection(hits, labels, texts)
    yield path, pdf, texts, project
    pdf.close()


def found(project, category):
    return {" ".join(i.text.split()) for i in project.items if i.category == category}


def test_finds_uk_personal_data(sample):
    _, _, _, p = sample
    assert {"07700 900123", "+44 (0)113 496 0000"} <= found(p, detect.PHONE)
    assert "AB 12 34 56 C" in found(p, detect.NI)
    assert "943 476 5919" in found(p, detect.NHS)
    assert "14/03/1985" in found(p, detect.DOB)
    assert {"40-11-62", "12345678"} <= found(p, detect.BANK)
    assert "AB12 CDE" in found(p, detect.VEHICLE)
    addresses = found(p, detect.ADDRESS)
    assert any("12 Oak Tree Road" in a and "LS6 3AB" in a for a in addresses)
    assert any("4 Mill Lane" in a for a in addresses)
    names = found(p, detect.NAME)
    assert {"John Smith", "Sarah Patel", "Emma Clarke", "David O'Brien", "Okonkwo-Bell"} <= names


def test_ignores_common_words(sample):
    _, _, _, p = sample
    texts = {i.text for i in p.items}
    assert not any("Victoria" in t or t.startswith("Will") or "Monday" in t for t in texts)


def test_mentions_of_one_person_are_linked(sample):
    _, _, _, p = sample
    key = next(i.entity for i in p.items if i.text == "John Smith")
    linked = {" ".join(i.text.split()) for i in p.entity_items(key)}
    # full name, "Surname, First", initial, surname alone, first name alone, and their email
    assert {"John Smith", "Smith, John", "J. Smith", "Smith", "John", "john.smith@example.co.uk"} <= linked
    assert len({i.page for i in p.entity_items(key)}) == 2


def test_keeping_one_mention_keeps_them_all(sample):
    _, _, _, p = sample
    one = next(i for i in p.items if i.text == "J. Smith")
    p.set_entity(one.entity, False)
    assert all(not i.redact for i in p.entity_items(one.entity))
    others = [i for i in p.items if i.entity != one.entity]
    assert others and all(i.redact for i in others)
    p.set_entity(one.entity, True)


def test_manual_text_is_redacted_everywhere(sample):
    _, _, texts, p = sample
    start = texts[1].text.index("policy")
    ent, n = p.add_text(1, start, start + len("policy"), texts)
    assert n == 1 and ent.category == detect.OTHER
    p.delete_entity(ent.key)
    start = texts[0].text.index("Grievance")
    ent, n = p.add_text(0, start, start + len("Grievance"), texts)
    assert n == 1 and all(i.redact for i in p.entity_items(ent.key))
    p.delete_entity(ent.key)


def test_rects_are_on_the_page(sample):
    _, pdf, _, p = sample
    for it in p.items:
        w, h = pdf.sizes[it.page]
        for x0, y0, x1, y1 in it.rects:
            assert -2 <= x0 < x1 <= w + 2 and -2 <= y0 < y1 <= h + 2


def test_save_and_load_round_trip(sample, tmp_path):
    path, _, _, p = sample
    p.pdf_path = str(tmp_path / "copy.pdf")
    p.save()
    q = Project.load(Project.sidecar_path(p.pdf_path), p.pdf_path)
    assert [(i.id, i.entity, i.redact, i.rects) for i in q.items] == \
           [(i.id, i.entity, i.redact, i.rects) for i in p.items]
    p.pdf_path = str(path)


def test_export_removes_redacted_text(sample, tmp_path):
    path, _, _, p = sample
    keep = next(i.entity for i in p.items if i.text == "John Smith")
    p.set_entity(keep, False)
    out = tmp_path / "bundle_redacted.pdf"
    export(p, str(out), dpi=100, operator="Tester", reviewed=True)
    doc = pdfium.PdfDocument(str(out))
    assert len(doc) == 2
    # flattened: no text layer at all, so nothing redacted can be copied out
    assert all(doc[i].get_textpage().get_text_range().strip() == "" for i in range(len(doc)))
    doc.close()
    js, txt = log_paths(out)
    data = json.loads(js.read_text())
    assert data["source"]["pages"] == 2 and data["operator_confirmed_full_review"]
    assert data["kept_by_category"]["Name"] >= 5
    # the log must not repeat personal data
    raw = js.read_text() + txt.read_text()
    for secret in ("Patel", "07700", "LS6", "943 476"):
        assert secret not in raw
    p.set_entity(keep, True)


def test_redaction_is_burned_in(sample, tmp_path):
    _, _, _, p = sample
    it = next(i for i in p.items if i.category == detect.PHONE)
    out = tmp_path / "burn.pdf"
    export(p, str(out), dpi=100)
    out_pdf = PdfFile(str(out))
    img = out_pdf.render(it.page, 100 / 72)
    out_pdf.close()
    x0, y0, x1, y1 = it.rects[0]
    s = 100 / 72
    cx, cy = int((x0 + x1) / 2 * s), int((y0 + y1) / 2 * s)
    assert max(img.getpixel((cx, cy))) < 40  # black box


def test_uk_number_checks():
    assert detect.phone_key("+44 (0)113 496 0000") == "01134960000"
    assert detect.phone_key("07700 900123") == "07700900123"
    assert detect.phone_key("0123") is None
    assert detect._nhs_ok("9434765919") and not detect._nhs_ok("9434765918")
    assert detect._luhn("4111111111111111") and not detect._luhn("4111111111111112")
