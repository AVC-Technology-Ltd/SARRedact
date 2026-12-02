# Third-party notices

The Windows release of SARRedact includes the following components. Their licence texts are in
the `licenses` folder of the download.

| Component | Use | Licence |
|---|---|---|
| [PDFium](https://pdfium.googlesource.com/pdfium/) via [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | Reading, rendering and writing PDFs | Apache-2.0 / BSD-3-Clause (PDFium: BSD-3-Clause and bundled third-party licences) |
| [Pillow](https://python-pillow.org) | Image handling during export | MIT-CMU (HPND) |
| [Qt 6](https://www.qt.io) via [PySide6](https://doc.qt.io/qtforpython-6/) | User interface | LGPL-3.0 |

Qt is shipped as separate, replaceable DLLs (one-folder build), as the LGPL requires. The Qt
source code is available from <https://download.qt.io/official_releases/qt/>.

Optional, not bundled: [spaCy](https://spacy.io) (MIT) and its `en_core_web_sm` model (MIT)
are used for extra name detection if you install them yourself when running from source.
