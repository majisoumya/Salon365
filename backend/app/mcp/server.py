"""Stateless Streamable HTTP MCP Server Router for Vercel & FastAPI."""

import json
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.db.session import get_db
from app.mcp.auth import authenticate_mcp_request
from app.mcp.tools import MCP_TOOL_REGISTRY

logger = logging.getLogger(__name__)

mcp_router = APIRouter(tags=["Salon360 Custom MCP"])

MCP_PROTOCOL_VERSION = "2025-03-26"


def _jsonrpc_ok(req_id: Any, result: Dict[str, Any], session_id: Optional[str] = None) -> JSONResponse:
    headers = {"Mcp-Session-Id": session_id} if session_id else {}
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"jsonrpc": "2.0", "id": req_id, "result": result},
        headers=headers,
    )


def _jsonrpc_err(
    req_id: Any,
    code: int,
    message: str,
    http_status: int = status.HTTP_200_OK,
    data: Optional[Any] = None,
) -> JSONResponse:
    err: Dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return JSONResponse(
        status_code=http_status,
        content={"jsonrpc": "2.0", "id": req_id, "error": err},
    )


async def _handle_mcp_post(request: Request, db: AsyncSession) -> Response:
    ctx = await authenticate_mcp_request(request, db)
    session_id = request.headers.get("Mcp-Session-Id")

    try:
        payload = await request.json()
    except Exception:
        return _jsonrpc_err(None, -32700, "Parse error: invalid JSON", http_status=400)

    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0":
        return _jsonrpc_err(
            payload.get("id") if isinstance(payload, dict) else None,
            -32600,
            "Invalid Request: expected JSON-RPC 2.0 object",
            http_status=400,
        )

    req_id = payload.get("id")
    method = payload.get("method")
    params = payload.get("params") or {}

    if method == "notifications/initialized":
        return Response(status_code=status.HTTP_202_ACCEPTED)

    if method == "ping":
        return _jsonrpc_ok(req_id, {}, session_id=session_id)

    if method == "initialize":
        return _jsonrpc_ok(
            req_id,
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {
                    "tools": {"listChanged": False},
                },
                "serverInfo": {
                    "name": "salon360-mcp",
                    "version": "1.0.0",
                },
            },
            session_id=session_id,
        )

    if method == "tools/list":
        tools_payload = [
            {
                "name": spec.name,
                "description": spec.description,
                "inputSchema": spec.input_model.model_json_schema(),
                "annotations": {
                    "readOnlyHint": spec.read_only,
                    "destructiveHint": not spec.read_only,
                },
            }
            for spec in MCP_TOOL_REGISTRY.values()
        ]
        return _jsonrpc_ok(req_id, {"tools": tools_payload}, session_id=session_id)

    if method == "tools/call":
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return _jsonrpc_err(req_id, -32602, "Invalid params: 'name' is required")
        tool_name = params["name"]
        tool_args = params.get("arguments") or {}
        spec = MCP_TOOL_REGISTRY.get(tool_name)
        if not spec:
            return _jsonrpc_err(req_id, -32601, f"Unknown MCP tool: {tool_name}")

        try:
            validated = spec.input_model.model_validate(tool_args)
        except ValidationError as exc:
            return _jsonrpc_ok(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps({"error": "VALIDATION_ERROR", "details": exc.errors()})}],
                    "isError": True,
                },
                session_id=session_id,
            )

        try:
            result = await spec.handler(db, ctx, validated)
            return _jsonrpc_ok(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps(result, default=str)}],
                    "structuredContent": result,
                    "isError": False,
                },
                session_id=session_id,
            )
        except AppException as exc:
            return _jsonrpc_ok(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps({"error": exc.code, "message": exc.message, "status_code": exc.status_code}),
                        }
                    ],
                    "isError": True,
                },
                session_id=session_id,
            )
        except Exception as exc:
            logger.exception("Unhandled error in MCP tool %s", tool_name)
            return _jsonrpc_ok(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps({"error": "INTERNAL_ERROR", "message": str(exc)})}],
                    "isError": True,
                },
                session_id=session_id,
            )

    return _jsonrpc_err(req_id, -32601, f"Method not found: {method}")


@mcp_router.post("/mcp")
@mcp_router.post("/mcp/")
async def mcp_streamable_http_post(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Stateless Streamable HTTP MCP JSON-RPC endpoint."""
    return await _handle_mcp_post(request, db)


@mcp_router.get("/mcp")
@mcp_router.get("/mcp/")
async def mcp_streamable_http_get() -> Response:
    """Serverless stateless MCP does not hold open background SSE GET streams."""
    return JSONResponse(
        status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
        content={"error": "SSE stream GET is disabled in stateless Vercel serverless mode; use POST /mcp/."},
    )


@mcp_router.delete("/mcp")
@mcp_router.delete("/mcp/")
async def mcp_streamable_http_delete(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    await authenticate_mcp_request(request, db)
    return Response(status_code=status.HTTP_200_OK)
