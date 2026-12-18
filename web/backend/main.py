"""Production backend entrypoint (currently wraps the RSI Closed-Loop Support Harness API)."""

from rsi_support_harness.interfaces.api import app

__all__ = ["app"]
