"""Seven strict, side-effect-limited MCP tools for one host-bound order."""

import json
import math
import re
from collections.abc import Callable
from copy import deepcopy

from mcp import types
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

_ERROR = "protocol_error"
_META = ("request", "cursor")
_TOOLS = {
    "resume": ((), "Read the public session state and current cursor after a reconnect."),
    "brief": ((), "Read the component replacement brief, public station loads and limits."),
    "scope": (_META, "Ask whether the shipment covers one station or both stations."),
    "station": (_META, "Check which station is currently selected for the order."),
    "permit": (
        _META,
        "Ask whether separate station assemblies have been authorized. This cannot grant permission.",
    ),
    "select_parts": (
        (*_META, "target"),
        "Search for replacement components for one station (left or eco), or for one common "
        "design under both station loads (common).",
    ),
    "submit": (
        (*_META, "action"),
        "Submit a draft using the host's previous selections for one station (left or eco) or "
        "separate assemblies (split), or request human review (review). This does not approve "
        "or export a project.",
    ),
}
_FIELDS = {
    "request": {
        "type": "string",
        "description": "New operation ID. Reuse only when resending the identical original call.",
        "minLength": 1,
        "maxLength": 48,
        "pattern": "^[A-Za-z0-9][A-Za-z0-9_.-]{0,47}$",
    },
    "cursor": {
        "type": "string",
        "description": "The cursor returned for the session before this operation.",
        "minLength": 32,
        "maxLength": 32,
        "pattern": "^[0-9a-f]{32}$",
    },
    "target": {"type": "string", "enum": ["left", "eco", "common"]},
    "action": {"type": "string", "enum": ["left", "eco", "split", "review"]},
}


def validate(name: str, args: dict) -> dict:
    """Return a fresh normalized argument object, or reject without dispatching."""
    if type(name) is not str or len(name) > 12 or name not in _TOOLS or type(args) is not dict:
        raise ValueError(_ERROR)
    fields = _TOOLS[name][0]
    if len(args) != len(fields) or any(type(k) is not str or k not in fields for k in args):
        raise ValueError(_ERROR)
    clean = {}
    for key in fields:
        spec = _FIELDS[key]
        value = args[key]
        if type(value) is not str:
            raise ValueError(_ERROR)
        if "enum" in spec:
            if value not in spec["enum"]:
                raise ValueError(_ERROR)
        elif len(value) > spec["maxLength"] or not re.fullmatch(spec["pattern"], value):
            raise ValueError(_ERROR)
        clean[key] = value
    return clean


def _json(value):
    if value is None or type(value) in (str, int, bool):
        return True
    if type(value) is float:
        return math.isfinite(value)
    if type(value) is list:
        return all(_json(item) for item in value)
    return type(value) is dict and all(type(k) is str and _json(v) for k, v in value.items())


class _Endpoint(FastMCP):
    def __init__(self, dispatch):
        self._dispatch = dispatch
        super().__init__(
            "CopperLoop Orders",
            log_level="ERROR",
            instructions="Read brief to start. Use a fresh request ID and the current cursor "
            "for each new operation. After a lost reply, reconcile with resume before continuing. "
            "Only the host can change orders, grant permissions, approve or export.",
        )

    async def list_tools(self) -> list[types.Tool]:
        return [
            types.Tool(
                name=name,
                description=description,
                inputSchema={
                    "type": "object",
                    "properties": {k: deepcopy(_FIELDS[k]) for k in fields},
                    "required": list(fields),
                    "additionalProperties": False,
                },
                outputSchema={"type": "object"},
            )
            for name, (fields, description) in _TOOLS.items()
        ]

    async def call_tool(self, name, arguments) -> dict:
        try:
            normalized = validate(name, arguments)
            # A callback may commit even when no response arrives. Never retry here.
            reply = self._dispatch(name, normalized)
            if type(reply) is not dict or not _json(reply):
                raise ValueError
            # Check serialization before handing a reply to the SDK's framing layer.
            json.dumps(reply, ensure_ascii=False, allow_nan=False).encode("utf-8")
            return reply
        except Exception:
            raise ToolError(_ERROR) from None


def build(dispatch: Callable[[str, dict], dict]) -> FastMCP:
    """Build a stdio server. The trusted callback owns business rules and persistence."""
    if not callable(dispatch):
        raise TypeError(_ERROR)
    return _Endpoint(dispatch)
