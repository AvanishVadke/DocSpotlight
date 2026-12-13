"""Where things live, and which folders are worth looking in."""
from __future__ import annotations
import os
import sys


def data_dir() -> str:
    override = os.environ.get("DOCSPOTLIGHT_DATA")
    if override:
        base = override
    elif sys.platform == "win32":
        base = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "DocSpotlight")
    else:
        base = os.path.join(os.path.expanduser("~"), ".local", "share", "DocSpotlight")
    os.makedirs(base, exist_ok=True)
    return base


def default_roots() -> list[str]:
    if sys.platform == "win32":
        return [os.environ.get("SystemDrive", "C:") + "\\"]
    return [os.path.expanduser("~")]


def priority_dirs() -> list[str]:
    """Folders people actually keep documents in. Indexed first."""
    home = os.path.expanduser("~")
    out = [os.path.join(home, n) for n in ("Documents", "Desktop", "Downloads")]
    try:
        out += [os.path.join(home, n) for n in os.listdir(home) if n.lower().startswith("onedrive")]
    except OSError:
        pass
    return [d for d in out if os.path.isdir(d)]


# Never worth looking inside (names compared lower-case).
SKIP_ANYWHERE = {
    "appdata", "node_modules", ".git", ".svn", "__pycache__", "site-packages", ".venv", "venv",
    ".cache", ".gradle", ".m2", ".npm", ".nuget", ".vscode", "$recycle.bin", "system volume information",
    ".thumbnails", ".trash",
}
# Only skipped when directly under a drive root (so a user folder called "Windows" is still searched).
SKIP_AT_DRIVE_ROOT = {
    "windows", "program files", "program files (x86)", "programdata", "recovery", "perflogs",
    "msocache", "windows.old", "intel", "amd", "nvidia", "$windows.~bt", "$windows.~ws",
}

# Files that appear in the name index.
CONTENT_EXT = {".pdf", ".docx", ".pptx", ".xlsx", ".xlsm", ".txt", ".csv", ".rtf", ".odt", ".ods", ".odp"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
NAME_ONLY_EXT = {".doc", ".xls", ".ppt"} | IMAGE_EXT
ALL_EXT = CONTENT_EXT | NAME_ONLY_EXT

TYPE_FILTERS = {
    "All": None,
    "PDF": {".pdf"},
    "Word": {".doc", ".docx", ".odt", ".rtf"},
    "Excel": {".xls", ".xlsx", ".xlsm", ".ods", ".csv"},
    "Slides": {".ppt", ".pptx", ".odp"},
    "Text": {".txt"},
    "Pictures": {".jpg", ".jpeg", ".png", ".tif", ".tiff"},
}

# A folder containing any of these is a software project: its notes and READMEs are clutter, so skip it.
PROJECT_MARKERS = {
    "package.json", ".git", "pom.xml", "build.gradle", "pyproject.toml", "setup.py", "cargo.toml",
    "go.mod", "composer.json", "pubspec.yaml", "gemfile", "requirements.txt", "manage.py",
}
