"""Outils partagés : chemins, téléchargement traçable, lecture des TSV Eurostat."""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yaml

import sys

for _stream in (sys.stdout, sys.stderr):  # consoles Windows en cp1252
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
WEB_DATA = ROOT / "web" / "data"

USER_AGENT = "carte-pression-touristique/0.1 (pipeline de recherche, usage non commercial)"


def load_yaml(name: str) -> dict:
    with open(CONFIG / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def download(url: str, dest: Path, licence: str, force: bool = False, timeout: int = 300) -> Path:
    """Télécharge `url` vers `dest` et écrit `dest.meta.json` (URL, date, licence, sha256).

    Idempotent : ne retélécharge pas si le fichier existe, sauf `force=True`.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    meta_path = dest.with_name(dest.name + ".meta.json")
    if dest.exists() and meta_path.exists() and not force:
        return dest
    r = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
    r.raise_for_status()
    dest.write_bytes(r.content)
    meta = {
        "url": url,
        "date_extraction": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "licence": licence,
        "sha256": hashlib.sha256(r.content).hexdigest(),
        "octets": len(r.content),
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return dest


def read_meta(path: Path) -> dict:
    return json.loads(path.with_name(path.name + ".meta.json").read_text(encoding="utf-8"))


_VAL = re.compile(r"^\s*([0-9.eE+-]+|:)\s*([a-z]*)\s*$")


def read_eurostat_tsv(path: Path, filters: dict[str, set[str] | str] | None = None) -> pd.DataFrame:
    """Lit un TSV Eurostat (format SDMX 2.1 'TSV') en format long.

    Colonnes : une par dimension + `time`, `value` (float, NaN si ':'), `flag`.
    `filters` restreint les dimensions lues (accélère fortement la lecture).
    """
    filters = {k: ({v} if isinstance(v, str) else set(v)) for k, v in (filters or {}).items()}
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        header = f.readline().rstrip("\n").split("\t")
        dims = header[0].split("\\")[0].split(",")
        times = [t.strip() for t in header[1:]]
        idx = {d: i for i, d in enumerate(dims)}
        for line in f:
            parts = line.rstrip("\n").split("\t")
            key = parts[0].split(",")
            if any(key[idx[d]] not in allowed for d, allowed in filters.items()):
                continue
            for t, cell in zip(times, parts[1:]):
                m = _VAL.match(cell)
                if not m:
                    continue
                raw, flag = m.groups()
                if raw == ":" and not flag:
                    continue
                value = float("nan") if raw == ":" else float(raw)
                rows.append((*key, t, value, flag))
    return pd.DataFrame(rows, columns=[*dims, "time", "value", "flag"])


def days_in_month(year: int, month: int) -> int:
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    return (nxt - dt.date(year, month, 1)).days


def read_jsonstat2(path: Path) -> pd.DataFrame:
    """JSON-stat 2.0 → DataFrame long : une colonne par dimension (code), `<dim>_label`, `value`, `status`."""
    js = json.loads(Path(path).read_text(encoding="utf-8"))
    ids, size = js["id"], js["size"]
    cats = [js["dimension"][d]["category"] for d in ids]
    index = [sorted(c["index"], key=c["index"].get) if isinstance(c["index"], dict) else c["index"] for c in cats]
    vals = js["value"]
    status = js.get("status") or {}
    if isinstance(vals, dict):
        vals = [vals.get(str(i)) for i in range(int(np.prod(size)))]
    rows = []
    for flat, v in enumerate(vals):
        pos, rem = [], flat
        for s_ in reversed(size):
            pos.append(rem % s_)
            rem //= s_
        pos = pos[::-1]
        key = [index[i][pos[i]] for i in range(len(ids))]
        st = status.get(str(flat)) if isinstance(status, dict) else (status[flat] if flat < len(status) else None)
        rows.append((*key, v, st))
    df = pd.DataFrame(rows, columns=[*ids, "value", "status"])
    for d, c in zip(ids, cats):
        df[d + "_label"] = df[d].map(c.get("label", {}))
    return df
