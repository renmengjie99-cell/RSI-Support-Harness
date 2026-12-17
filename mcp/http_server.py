"""Post-final: MCP over HTTP (FastAPI)。

端点：
- GET  /health   （无鉴权，只返回存活信息）
- POST /mcp      （Bearer token；JSON-RPC：initialize / ping / tools/list / tools/call）
- POST /confirm  （Bearer token；执行待确认的写工具）
- POST /cancel   （Bearer token；取消待确认的写工具）

鉴权：Authorization: Bearer <MCP_HTTP_TOKEN>；token 未配置时 fail-closed。
兼容上游 corecoder.mcp_http.HTTPMCPClient：JSON 响应、notification 返回 202。
"""

from __future__ import annotations

import hmac
import os
import sys
from pathlib import Path

from fastapi import Body, FastAPI, Request, Response
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from .gateway import PROTOCOL_VERSION, SERVER_VERSION, ToolGateway


def create_app(*, token=None, gateway=None) -> FastAPI:
    expected = os.getenv("MCP_HTTP_TOKEN", "") if token is None else token
    gw = gateway or ToolGateway()
    app = FastAPI(
        title="CoreCoder CS MCP (HTTP)",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    def _auth(request: Request):
        if not expected:
            return JSONResponse(
                status_code=503, content={"error": "mcp_http_token_not_configured"}
            )
        scheme, _, provided = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(
            provided.strip().encode("utf-8"), expected.encode("utf-8")
        ):
            return JSONResponse(
                status_code=401,
                content={"error": "unauthorized"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        return None

    def _identity(request: Request):
        return (
            request.headers.get("x-customer-id") or "mcp",
            request.headers.get("x-session-id") or "mcp",
        )

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "corecoder-cs-mcp-http", "tools": len(gw.tools)}

    @app.post("/mcp")
    def mcp_endpoint(request: Request, payload: dict = Body(...)):
        denied = _auth(request)
        if denied is not None:
            return denied
        if "id" not in payload:
            return Response(status_code=202)
        req_id = payload.get("id")
        method = payload.get("method")
        params = payload.get("params") or {}
        if not isinstance(params, dict):
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "params must be an object"},
                }
            )

        if method == "initialize":
            result = {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "corecoder-cs", "version": SERVER_VERSION},
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": gw.list_tools()}
        elif method == "tools/call":
            name = params.get("name") or ""
            arguments = params.get("arguments") or {}
            if not isinstance(arguments, dict):
                return JSONResponse(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32602, "message": "arguments must be an object"},
                    }
                )
            customer_id, session_id = _identity(request)
            result = gw.call(name, arguments, customer_id=customer_id, session_id=session_id)
        else:
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"method not found: {method}"},
                }
            )

        return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": result})

    @app.post("/confirm")
    def confirm_endpoint(request: Request, payload: dict = Body(...)):
        denied = _auth(request)
        if denied is not None:
            return denied
        customer_id = payload.get("customer_id") or request.headers.get("x-customer-id") or "mcp"
        session_id = payload.get("session_id") or request.headers.get("x-session-id") or "mcp"
        status_code, body = gw.confirm(customer_id, session_id, payload.get("confirmation_id"))
        return JSONResponse(status_code=status_code, content=body)

    @app.post("/cancel")
    def cancel_endpoint(request: Request, payload: dict = Body(...)):
        denied = _auth(request)
        if denied is not None:
            return denied
        customer_id = payload.get("customer_id") or request.headers.get("x-customer-id") or "mcp"
        session_id = payload.get("session_id") or request.headers.get("x-session-id") or "mcp"
        status_code, body = gw.cancel(customer_id, session_id)
        return JSONResponse(status_code=status_code, content=body)

    return app


def main() -> None:
    token = os.getenv("MCP_HTTP_TOKEN", "").strip()
    if not token:
        raise SystemExit("MCP_HTTP_TOKEN is required; refusing to start an unauthenticated server.")
    import uvicorn

    host = os.getenv("MCP_HTTP_HOST", "127.0.0.1")
    port = int(os.getenv("MCP_HTTP_PORT", "8765"))
    uvicorn.run(create_app(token=token), host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
