"""Production backend entrypoint (currently wraps the SupportLoop API)."""

from supportloop.interfaces.api import app

__all__ = ["app"]
