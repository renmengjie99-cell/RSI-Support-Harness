"""Production backend entrypoint (currently wraps the RSI Support Harness API)."""

from rsi_support_harness.interfaces.api import app

__all__ = ["app"]
