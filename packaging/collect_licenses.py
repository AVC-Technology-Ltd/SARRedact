"""Copy the licence files of the bundled third-party packages into <dest>/licenses/<package>/."""
import importlib.metadata as md
import shutil
import sys
from pathlib import Path

PACKAGES = ["pypdfium2", "pypdfium2_raw", "pillow", "PySide6_Essentials", "shiboken6"]


def main(dest: str) -> None:
    root = Path(dest) / "licenses"
    root.mkdir(parents=True, exist_ok=True)
    # Qt (PySide6, shiboken6) is used under the LGPL v3, which builds on the GPL v3 text
    for f in (Path(__file__).parent / "licenses").glob("*.txt"):
        shutil.copy(f, root / f.name)
    for name in PACKAGES:
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            continue
        out = root / name
        for f in dist.files or []:
            parts = [p.lower() for p in f.parts]
            if any(k in p for p in parts for k in ("licen", "copying", "notice")):
                src = Path(f.locate())
                # Qt wheels ship only their commercial licence text; the LGPL texts come from
                # packaging/licenses instead (see main)
                if src.is_file() and "Commercial" not in src.name:
                    out.mkdir(parents=True, exist_ok=True)
                    shutil.copy(src, out / src.name)
        print(name, "->", sorted(p.name for p in out.glob("*")) if out.exists() else "no licence files found")


if __name__ == "__main__":
    main(sys.argv[1])
