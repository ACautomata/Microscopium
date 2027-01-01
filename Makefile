# Microscopium task runner. Test targets for the microscopium library.
# Git Flow lint, Python OOP lint, repo bootstrap, branch lifecycle and AI review
# are provided by the Sagittarius plugin, not repo-local scripts.

PYTHON ?= python3

.PHONY: help test check test-lean-compat

help:
	@echo "help                   - list available tasks"
	@echo "test                   - run the unit test suite"
	@echo "check                  - run the unit test suite (same checks CI runs)"
	@echo "test-lean-compat       - test Audit.lean with LEAN_VERSION on PATH"

test:
	$(PYTHON) -m unittest discover -s tests

check: test

test-lean-compat:
	@test -n "$(LEAN_VERSION)"
	$(PYTHON) -m unittest discover -s tests -k test_audit_compatibility
