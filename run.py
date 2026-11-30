"""Orchestrateur multiplateforme (équivalent du Makefile, utilisable sans `make`).

  python run.py ingest   télécharge les sources (Eurostat, GISCO, SSB, OpenHolidays, ISTAT, Hagstofa, Statistics Finland, OFS) avec .meta.json
  python run.py build    harmonise, estime, calcule les indices, exporte web/data, valide
  python run.py test     lance pytest
  python run.py web      sert web/ sur http://localhost:8765
  python run.py all      ingest + build + test
  python run.py clean    supprime data/processed et web/data (pas data/raw)
  python run.py fresh    clean + ingest --force + build + test (reconstruction depuis zéro)
  python run.py deploy   publie web/ sur la branche gh-pages (GitHub Pages)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

os.environ.setdefault("PYTHONUTF8", "1")

from pipeline import (  # noqa: E402
    estimate, export, geometry, harmonize, holidays, indices, ingest_communes, ingest_eurostat, ingest_gisco,
    ingest_holidays, ingest_osm, ingest_ssb, proxy_osm, validate,
)
from pipeline.common import PROCESSED, ROOT, WEB_DATA  # noqa: E402


def ingest(force=False):
    ingest_eurostat.main(force)
    ingest_gisco.main(force)
    ingest_ssb.main(force)
    ingest_holidays.main(force)
    ingest_communes.main(force)
    ingest_osm.main(force)


def build():
    harmonize.main()
    geometry.main()
    proxy_osm.main()
    estimate.main()
    holidays.main()
    indices.main()
    export.main()
    validate.main()
    shutil.copy(ROOT / "METHODOLOGIE.md", ROOT / "web" / "METHODOLOGIE.md")


def test():
    sys.exit(subprocess.call([sys.executable, "-m", "pytest", "-q", str(ROOT / "tests")], cwd=ROOT))


def web():
    subprocess.call([sys.executable, "-m", "http.server", "8765", "--directory", str(ROOT / "web")])


def deploy():
    """Publie le dossier web/ (après build) sur la branche gh-pages de origin."""
    subprocess.check_call(["git", "subtree", "split", "--prefix", "web", "-b", "gh-pages-tmp"], cwd=ROOT)
    subprocess.check_call(["git", "push", "-f", "origin", "gh-pages-tmp:gh-pages"], cwd=ROOT)
    subprocess.check_call(["git", "branch", "-D", "gh-pages-tmp"], cwd=ROOT)


def clean():
    for d in (PROCESSED, WEB_DATA):
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "ingest":
        ingest("--force" in sys.argv)
    elif cmd == "build":
        build()
    elif cmd == "test":
        test()
    elif cmd == "web":
        web()
    elif cmd == "deploy":
        deploy()
    elif cmd == "clean":
        clean()
    elif cmd == "all":
        ingest(); build(); test()
    elif cmd == "fresh":
        clean(); ingest(True); build(); test()
    else:
        print(__doc__)
