PYTHON ?= python3.12

.PHONY: build-JourneyApiFunction

build-JourneyApiFunction:
	$(PYTHON) infrastructure/build_lambda.py "$(ARTIFACTS_DIR)"
	$(PYTHON) -m pip install -r backend/requirements.txt --platform manylinux_2_28_aarch64 --platform manylinux2014_aarch64 --implementation cp --python-version 3.12 --abi cp312 --only-binary=:all: --no-compile --target "$(ARTIFACTS_DIR)"

.PHONY: build-MonitorFunction

build-MonitorFunction: build-JourneyApiFunction
