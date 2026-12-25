"""Build the two ZIPs to attach to a GitHub release: python make_release.py"""

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKIP = {"__pycache__", "data", ".venv", ".git", ".github", "dist"}
APP = ["peoples_charts", "logo", "screenshots", "tests", "ThePeoplesCharts-CLI", "run.py", "requirements.txt",
       "start.sh", "start.bat", "make_release.py", "README.md", "SECURITY.md", "LICENSE", ".gitignore",
       ".gitattributes"]


def files(path):
    for found in sorted(path.rglob("*")) if path.is_dir() else [path]:
        relative = found.relative_to(ROOT)
        if found.is_file() and not SKIP & set(relative.parts) and found.suffix not in (".pyc", ".zip") \
                and found.name != "decisions.json":
            yield found


def make(name, folder, base, entries):
    target = ROOT / "dist" / name
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for entry in entries:
            for found in files(ROOT / entry):
                archive.write(found, f"{folder}/{found.relative_to(base).as_posix()}")
    print(f"built {target.relative_to(ROOT)}")


if __name__ == "__main__":
    make("ThePeoplesCharts.zip", "ThePeoplesCharts", ROOT, APP)
    make("ThePeoplesCharts-CLI.zip", "ThePeoplesCharts-CLI", ROOT / "ThePeoplesCharts-CLI", ["ThePeoplesCharts-CLI"])
