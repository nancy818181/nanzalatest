"""2.9.167 (owner): one folder on this computer where documents are dropped; the program reads them and prepares the entries.

Main folder / <Company name> / file: a file inside a company's folder belongs to that company. A file left in the main folder waits
until the user says which company it is for. Nothing is deleted, nothing leaves the computer, and nothing is saved without the review."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
from pathlib import Path

SUFFIXES = (".pdf", ".png", ".jpg", ".jpeg")
SETTLED_SECONDS = 3  # a file still being copied is left for the next look


def _store(data_dir): return Path(data_dir) / "document_folder.json"


def load(data_dir):
    try: data = json.loads(_store(data_dir).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError): data = {}
    if not isinstance(data, dict): data = {}
    return {"folder": str(data.get("folder") or ""), "done": data["done"] if isinstance(data.get("done"), dict) else {}}


def _save(data_dir, data):
    path = _store(data_dir); path.parent.mkdir(parents=True, exist_ok=True); part = path.with_suffix(".part")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8"); part.replace(path)


def set_folder(data_dir, folder):
    data = load(data_dir); data["folder"] = str(folder); _save(data_dir, data)


def folder_name(company):
    """The company's name as Windows accepts it for a folder."""
    name = re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(company or ""))).strip(" .")[:80].strip(" .")
    return f"{name}_" if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name) else name


def company_folder(data_dir, company, create=True):
    main, name = load(data_dir)["folder"], folder_name(company)
    if not main or not name: return None
    path = Path(main) / name
    if create: path.mkdir(parents=True, exist_ok=True)
    return path


_known = {}  # (path, size, time) -> fingerprint: a folder with many documents is not read again at every look


def fingerprint(path):
    info = Path(path).stat(); key = (str(path), info.st_size, info.st_mtime_ns)
    if key not in _known: _known[key] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return _known[key]


def _files(folder, now):
    try: found = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in SUFFIXES and p.is_file() and not p.name.startswith(("~", ".")))
    except OSError: return []
    settled = []
    for path in found:
        try: info = path.stat()
        except OSError: continue
        if info.st_size and now - info.st_mtime >= SETTLED_SECONDS or info.st_size and info.st_mtime > now: settled.append(path)
    return settled


def new_files(data_dir, company, now=None):
    """The documents of this company that were not entered yet."""
    folder = company_folder(data_dir, company, create=False); done = load(data_dir)["done"]
    if folder is None: return []
    result = []
    for path in _files(folder, time.time() if now is None else now):
        try:
            if f"{folder_name(company)}|{fingerprint(path)}" not in done: result.append(path)
        except OSError: continue  # open in another program: the next look
    return result


def unassigned(data_dir, now=None):
    """The documents in the main folder itself: no company yet."""
    main = load(data_dir)["folder"]
    return _files(main, time.time() if now is None else now) if main else []


def give_to(data_dir, path, company):
    """Move a document into the folder of a company; a file with the same name there is never overwritten."""
    path = Path(path); target = company_folder(data_dir, company)
    if target is None: raise ValueError("Choose the main folder first")
    if path.parent.resolve() == target.resolve(): return path
    place = target / path.name; number = 2
    while place.exists(): place = target / f"{path.stem} ({number}){path.suffix}"; number += 1
    shutil.move(str(path), str(place)); return place


def mark_done(data_dir, company, paths, reason="entered"):
    data = load(data_dir)
    for path in paths:
        try: data["done"][f"{folder_name(company)}|{fingerprint(path)}"] = {"file": Path(path).name, "day": time.strftime("%Y-%m-%d"), "reason": reason}
        except OSError: continue
    _save(data_dir, data)
