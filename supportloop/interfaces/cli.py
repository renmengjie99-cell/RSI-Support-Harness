"""CLI entrypoint for the SupportLoop API."""

from __future__ import annotations

import os


def main() -> None:
    import uvicorn

    host = os.getenv("CS_API_HOST", "127.0.0.1")
    port = int(os.getenv("CS_API_PORT", "8000"))
    uvicorn.run("supportloop.interfaces.api:app", host=host, port=port)


if __name__ == "__main__":
    main()
