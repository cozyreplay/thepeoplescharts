"""Pack the CLI into one file, peopleschart.pyz. Used by the installers."""

import shutil
import sys
import tempfile
import zipapp
from pathlib import Path

MAIN = """import sys

from peopleschart.cli import main

sys.argv[0] = "peopleschart"
sys.exit(main())
"""


def build(target):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as staging:
        shutil.copytree(Path(__file__).resolve().parent / "peopleschart", Path(staging) / "peopleschart",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (Path(staging) / "__main__.py").write_text(MAIN, encoding="utf-8")
        zipapp.create_archive(staging, target)


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "peopleschart.pyz")
