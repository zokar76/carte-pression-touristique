# Pipeline rejouable. Sous Windows sans `make`, utiliser : python run.py <cible>
PY ?= .venv/Scripts/python.exe
export PYTHONUTF8 = 1

.PHONY: all ingest build test web clean

all: ingest build test

ingest:
	$(PY) run.py ingest

build:
	$(PY) run.py build

test:
	$(PY) run.py test

web:
	$(PY) run.py web

clean:
	$(PY) run.py clean
