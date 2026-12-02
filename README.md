# SARRedact

**Free, offline PDF redaction for UK Subject Access Requests.**

When someone makes a Subject Access Request (SAR) under UK GDPR, the documents you release
must show *their* personal data but not other people's. SARRedact finds the personal data in
a PDF, highlights it, and lets you keep the requester's details with one click each. It runs
on your own PC: no uploads, no cloud, no subscription.

> **Status:** 0.1.0 beta 1, first public beta. As with any redaction, read the exported PDF through
> before releasing it.

## Download

Get the latest Windows build from the
[Releases page](https://github.com/AVC-Technology-Ltd/SARRedact/releases). Extract the zip and
run `SARRedact.exe`; nothing is installed. Windows 10 or 11, 64-bit.

The build is not yet code-signed, so Windows may say "Windows protected your PC". Click
**More info → Run anyway**.

## How it works

The four buttons down the right-hand side are the four steps, as in SARBlur:

1. **Open PDF:** pick the document bundle, or drag it onto the window.
2. **Find personal data:** every page is checked and everything found is highlighted in red
   and listed in the *Personal data* window, grouped by type.
3. **Keep visible:** click the requester's name (or email, address, phone...) on the page and
   press this button, or double-click it, or untick it in the list. **Every other place the
   same data appears is kept too**, and turns green. Press it again to redact it again.
   *Change this one only* flips a single highlight without touching the others.
4. **Export:** writes `<name>_redacted.pdf` and a redaction log (`.txt` and `.json`) with
   SHA-256 hashes of the original and the redacted copy. You must confirm you read every page.

Missed something? **Drag over it** on the page. If there is text under the box, that word or
phrase is redacted everywhere it appears in the document. A box over a picture, signature or
scanned page is redacted on that page only. *Document → Redact a word or phrase everywhere*
does the same from a search box.

Your review saves automatically next to the PDF (`<pdf>.sarredact.json`).

Keys: `K` keep, `R` redact, `Shift+K` this one only, `Del` remove a redaction you added,
`P` preview, `PgUp`/`PgDn` pages.

## What it finds

Tuned for UK documents:

- **Names:** after a title (Mr, Mrs, Dr, Cllr, PC...), from a list of common UK first names,
  in `Name:`, `From:`, `To:`, `Present:` style fields, after *Dear*, under sign-offs, and
  "Surname, First" in email headers
- **Email addresses, phone numbers** (UK mobile, landline, +44)
- **Postal addresses** (numbered street lines through to the postcode) and **postcodes**
- **National Insurance numbers, NHS numbers** (checksum verified), **dates of birth**
- **Bank details** (sort codes, account numbers, IBANs), **card numbers** (Luhn checked)
- **Vehicle registrations, IP addresses, passport and driving licence numbers**

### Linking: one decision, applied everywhere

Every mention of the same thing is linked together, so you decide once:

- a person's full name, `Mr Smith`, `J. Smith`, `Smith, John`, `JOHN SMITH`, and the surname
  or first name on its own elsewhere in the document are one person
- an email address made from their name (`john.smith@...`, `jsmith@...`) belongs to them
- phone numbers are matched however they are written (`07700 900123`, `+44 7700 900123`)
- an address is linked to every other appearance of its postcode

If a surname or first name belongs to more than one person in the document, its stand-alone
mentions are listed separately as "(more than one person)" so you decide those yourself.

If [spaCy](https://spacy.io) and its `en_core_web_sm` model are installed, SARRedact also uses
spaCy's name finder. It works without it.

## Redaction is permanent

Each exported page is rendered to an image with solid black boxes burned in, and a new PDF is
built from those images. None of the original PDF is carried over: no text layer, hidden
text, annotations, attachments or metadata. Redacted text cannot be copied, searched or
recovered. The exported PDF is therefore not searchable. The original file is never modified.

The redaction log records counts by category and page, never the redacted values themselves.

## Running from source (Windows)

Requires Python 3.11 or newer.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m sarredact
```

Run the tests with `.venv\Scripts\python -m pytest`. Check a build end to end with
`python -m sarredact --self-test`. `python -m sarredact.sample sample.pdf` writes a small
fictional SAR bundle to try it on.

Releases are built by [`.github/workflows/release.yml`](.github/workflows/release.yml) when a
`v*` tag is pushed. It packages the app with PyInstaller, self-tests it, and creates a draft
release.

## Known limitations (v0.1)

- **Scanned pages have no text**, so nothing is found on them automatically. SARRedact warns
  you which pages have no text; drag boxes over the personal data on those pages. OCR is
  planned.
- Detection is rule based. Names not in the first-name list and not after a title, label,
  greeting or sign-off can be missed, and some ordinary capitalised words may be flagged.
  The manual review step always matters.
- Password-protected PDFs must be unlocked first.
- No undo yet. The review is saved continuously, so nothing is lost on a crash.

## Support SARRedact

SARRedact is free and will stay free. If it saves you or your organisation time or money,
you can support its development at
<https://github.com/sponsors/AVC-Technology-Ltd>.

## Licence

Apache License 2.0. Uses PDFium via pypdfium2 (Apache-2.0 / BSD-3-Clause), Pillow (MIT-CMU)
and Qt via PySide6 (LGPLv3).
Copyright 2026 AVC Technology Ltd.

SARRedact is a tool to assist redaction; it is provided "as is", without warranty.
You remain responsible for reviewing every page before releasing a document.
