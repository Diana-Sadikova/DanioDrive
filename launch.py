# SPDX-FileCopyrightText: 2026 Diana G. Sadikova
# SPDX-License-Identifier: GPL-3.0-or-later
"""Start DanioDrive from its unpacked source distribution."""
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parent


def main():
    language = sys.argv.pop(1)
    if language == "--check":
        edition = sys.argv[1] if len(sys.argv) > 1 else "EN"
        if edition not in ("EN", "RU"):
            raise ValueError("Choose EN or RU")
        pins = (ROOT / edition / "requirements.txt").read_text(encoding="utf-8-sig").splitlines()
        try:
            for pin in pins:
                name, wanted = pin.split("==")
                if version(name) != wanted:
                    return 1
        except PackageNotFoundError:
            return 1
        return 0
    parts = {"RU": ("RU", "Компоненты"), "EN": ("EN", "Components")}
    app = ROOT.joinpath(*parts[language], "danio.py")
    sys.path.insert(0, str(app.parent))
    sys.argv[0] = str(app)
    runpy.run_path(str(app), run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main())
