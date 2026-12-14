# Invoked at repository root: make -f .github/rc1/Makefile [test|preflight].
# Neither local target can create or change a Release.
PYTHON ?= python3
.PHONY: test preflight
test:
	$(PYTHON) -B tools/release/test_release.py
	$(PYTHON) -B .github/rc1/test_delivery.py

preflight: test
	$(PYTHON) -B .github/rc1/deliver.py preflight
