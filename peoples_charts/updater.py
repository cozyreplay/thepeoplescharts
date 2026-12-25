"""Check GitHub for a newer release and install it over this copy. Your data is never touched."""

import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

REPO = "cozyreplay/thepeoplescharts"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
ASSET = "ThePeoplesCharts.zip"
ZIP_FOLDER = "ThePeoplesCharts"
REQUIRED = ("run.py", "requirements.txt", "peoples_charts/__init__.py")
KEEP = {"data", ".venv", ".git"}  # top-level folders an update never writes into
MAX_DOWNLOAD = 50 * 1024 * 1024
MAX_UNPACKED = 200 * 1024 * 1024


class UpdateError(Exception):
    """The message is shown to the user."""


def parse_version(text):
    """(major, minor, patch) from "v2.0" or "2.0.1", or None."""
    found = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?", str(text).strip())
    return tuple(int(part or 0) for part in found.groups()) if found else None


def fetch(url, limit=MAX_DOWNLOAD):
    request = urllib.request.Request(url, headers={"User-Agent": "ThePeoplesCharts-Updater"})
    with urllib.request.urlopen(request, timeout=20) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise UpdateError("The download is larger than expected.")
    return body


def latest_release():
    """The newest published release, or None if there are none."""
    try:
        data = json.loads(fetch(LATEST, 1024 * 1024))
        version = parse_version(data["tag_name"])
        asset = next((a for a in data["assets"] if a["name"] == ASSET), None)
        return version and {
            "version": ".".join(map(str, version)),
            "notes": str(data.get("body") or "")[:4000],
            "url": asset and asset["browser_download_url"],
            "digest": asset and asset.get("digest"),
        }
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise UpdateError(f"GitHub answered with error {error.code}. Try again later.") from error
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise UpdateError("Could not reach GitHub. Check your internet connection.") from error


def download(release):
    """The release ZIP, checked against the fingerprint GitHub publishes for it."""
    url, digest = release["url"], release["digest"] or ""
    if not url or not url.startswith(DOWNLOADS):
        raise UpdateError(f"This release has no {ASSET} to install.")
    if not digest.startswith("sha256:"):
        raise UpdateError("This release has no checksum, so it cannot be verified.")
    try:
        body = fetch(url)
    except OSError as error:
        raise UpdateError("The download failed. Nothing was changed.") from error
    if hashlib.sha256(body).hexdigest() != digest.removeprefix("sha256:"):
        raise UpdateError("The download does not match its checksum. Nothing was changed.")
    return body


def program_files(body):
    """{relative path: contents} from the ZIP, refusing anything that would land outside the app."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_UNPACKED:
                raise UpdateError("The release is larger than expected.")
            files = {}
            for info in archive.infolist():
                if info.is_dir():
                    continue
                parts = PurePosixPath(info.filename).parts
                if len(parts) < 2 or parts[0] != ZIP_FOLDER or ".." in parts or "\\" in info.filename \
                        or ":" in info.filename:
                    raise UpdateError("The release ZIP is not laid out as expected. Nothing was changed.")
                if parts[1].lower() not in KEEP:
                    files["/".join(parts[1:])] = archive.read(info)
    except zipfile.BadZipFile as error:
        raise UpdateError("The download is not a valid ZIP. Nothing was changed.") from error
    if not all(name in files for name in REQUIRED):
        raise UpdateError("The release ZIP is incomplete. Nothing was changed.")
    return files


def write_files(files, root):
    """Replace changed files. If any write fails, put everything back."""
    with tempfile.TemporaryDirectory() as backup:
        done = []  # (target, saved copy or None if the file is new)
        try:
            for number, (name, contents) in enumerate(files.items()):
                target = root / name
                saved = None
                if target.exists():
                    if target.read_bytes() == contents:
                        continue
                    saved = Path(backup) / str(number)
                    shutil.copy2(target, saved)
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_name(target.name + ".new")
                temporary.write_bytes(contents)
                if saved:
                    shutil.copymode(target, temporary)
                done.append((target, saved))
                os.replace(temporary, target)
        except OSError as error:
            for target, saved in reversed(done):
                target.with_name(target.name + ".new").unlink(missing_ok=True)
                if saved:
                    shutil.copy2(saved, target)
                else:
                    target.unlink(missing_ok=True)
            raise UpdateError(f"Could not write the new files, so nothing was changed. ({error})") from error


class Updater:
    FRESH = 6 * 60 * 60  # how long an answer from GitHub is reused
    RETRY = 10 * 60      # how long a failure is remembered

    def __init__(self, current, root):
        self.current = current
        self.root = Path(root)
        self.installed = None  # version written to disk, waiting for a restart
        self.release = None
        self.error = None
        self.checked = None
        self.lock = threading.Lock()

    def blocked(self):
        if (self.root / ".git").exists():
            return "This copy is a git checkout. Update it with “git pull”."
        return None

    def status(self, force=False):
        with self.lock:
            age = None if self.checked is None else time.monotonic() - self.checked
            if force or age is None or age > (self.RETRY if self.error else self.FRESH):
                try:
                    self.release, self.error = latest_release(), None
                except UpdateError as error:
                    self.release, self.error = None, str(error)
                self.checked = time.monotonic()
            latest = self.release and self.release["version"]
            return {
                "current": self.current,
                "latest": latest,
                "available": bool(latest) and parse_version(latest) > parse_version(self.installed or self.current),
                "installed": self.installed,
                "notes": self.release["notes"] if self.release else "",
                "blocked": self.blocked(),
                "error": self.error,
            }

    def install(self):
        """Install the release last reported by status(). Returns its version."""
        if self.blocked():
            raise UpdateError(self.blocked())
        status = self.status()
        if status["error"]:
            raise UpdateError(status["error"])
        if not status["available"]:
            raise UpdateError("There is no newer version to install.")
        with self.lock:
            release = self.release
            if self.installed != release["version"]:
                write_files(program_files(download(release)), self.root)
                self.installed = release["version"]
        return release["version"]
