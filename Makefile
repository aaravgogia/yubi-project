.PHONY: run test benchmark docker-run

PYTHON ?= python

run:
	pytest -v && PYTHONPATH=src $(PYTHON) -m bond_engine.main

test:
	pytest -v

benchmark:
	PYTHONPATH=src $(PYTHON) -m bond_engine.main

docker-run:
	docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine
