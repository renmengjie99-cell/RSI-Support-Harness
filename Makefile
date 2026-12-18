.PHONY: install test compile demo api mcp-http

install:
	python -m pip install -e ".[dev,evals]"

test:
	python -m pytest -q tests

compile:
	python -m compileall -q corecoder rsi_support_harness mcp

demo:
	python scripts/demo.py

api:
	uvicorn rsi_support_harness.interfaces.api:app --host 127.0.0.1 --port 8000

mcp-http:
	python -m mcp.http_server
