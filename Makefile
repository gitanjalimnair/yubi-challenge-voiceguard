.PHONY: run run-local test bench

# One command: build the container (runs the full test suite) and run the demo.
run:
	docker build -t voiceguard . && docker run --rm voiceguard

# Same demo without Docker (needs: pip install -r requirements.txt)
run-local:
	PYTHONPATH=src python3 -m voiceguard.cli demo

test:
	python3 -m pytest

bench:
	python3 scripts/benchmark.py --n 100000