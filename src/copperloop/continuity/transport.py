"""Strict, single-dispatch MCP boundary shared with the recovery controller."""

import math
from collections.abc import Callable
from typing import Annotated

from mcp import types
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError, WithJsonSchema

from ..blind.workorder import canonical

MAX_BYTES = 80_000
MAX_DEPTH = 24

_Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
_Object = Annotated[dict[str, JsonValue], WithJsonSchema({"type": "object"})]
_Number = Annotated[int | float, WithJsonSchema({"type": "number"})]


class _Operation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    session: _Hash = Field(description="Root session digest from the host.")
    op_id: str = Field(
        pattern=r"^[A-Za-z0-9_-]{1,48}$",
        description="Unique operation ID. Reuse only for the identical original request.",
    )
    previous: _Hash = Field(description="Last externally retained head before this operation.")


class _Window(_Operation):
    x: _Number
    y: _Number
    radius: _Number
    offset: int = 0
    limit: int = 32


class _Revision(_Operation):
    revision: int


class _Propose(_Revision):
    design: _Object


class _Edit(_Revision):
    values: dict[str, str]


class _Test(_Revision):
    plan: _Object


_META = tuple(_Operation.model_fields)
_TOOLS = {
    "brief": (_Operation, "Read the work order, design format, limits and default test plan."),
    "anchors": (_Operation, "Inspect original /LED_PWM and GND connection points."),
    "window": (
        _Window,
        "Inspect approximate local geometry in millimetres. Use radius up to 15 mm and "
        "limit 1 to 64. Follow next_offset to page. This does not certify clearance.",
    ),
    "draft": (_Operation, "Read the latest design and revision before editing."),
    "propose": (_Propose, "Replace the complete draft addendum with parts and tracks."),
    "edit": (_Edit, "Set existing passive part values by reference at the current revision."),
    "self_test": (_Test, "Test the current revision. You may use default_plan from brief."),
    "submit": (_Revision, "Seal the current revision for separate review without approving it."),
}


class _Issue(ValueError):
    """Only messages assembled from trusted field names and fixed reasons cross MCP."""


def _check_json(value, field, depth, remaining):
    # Count a lower bound before canonical encoding, including shared subtrees
    # in direct Python requests. Objects and arrays count as nesting levels.
    if depth > MAX_DEPTH:
        raise _Issue(f"{field}.too_deep")
    kind = type(value)
    if remaining is not None:
        remaining -= len(value) + 2 if kind is str else 1
        if remaining < 0:
            raise _Issue(f"{field}.too_large")
    if kind is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise _Issue(f"{field}.expected_string_key")
            remaining = _check_json(key, field, depth, remaining)
            remaining = _check_json(item, field, depth + 1, remaining)
    elif kind is list:
        for item in value:
            remaining = _check_json(item, field, depth + 1, remaining)
    elif kind is float:
        if not math.isfinite(value):
            raise _Issue(f"{field}.nonfinite")
    elif kind is str:
        try:
            value.encode("utf-8")
        except UnicodeError:
            raise _Issue(f"{field}.invalid_unicode") from None
    elif kind is int:
        try:
            digits = len(str(value))  # Python may reject conversion of very large integers.
        except ValueError:
            raise _Issue(f"{field}.invalid_integer") from None
        if remaining is not None:
            remaining -= digits - 1
            if remaining < 0:
                raise _Issue(f"{field}.too_large")
    elif kind is not bool and value is not None:
        raise _Issue(f"{field}.expected_json")
    return remaining


def _normalize(request):
    if type(request) is not dict:
        raise _Issue("request.fields.expected_object")
    if any(type(key) is not str for key in request):
        raise _Issue("request.fields.expected_string_key")
    name = request.get("tool")
    if type(name) is not str or name not in _TOOLS:
        raise _Issue("request.tool.unknown")
    if request.keys() - {*_META, "tool", "args"}:
        raise _Issue(f"{name}.request.unexpected_field")
    args = request.get("args")
    if type(args) is not dict:
        raise _Issue(f"{name}.args.expected_object")
    if any(type(key) is not str for key in args):
        raise _Issue(f"{name}.args.expected_string_key")
    model = _TOOLS[name][0]
    allowed = model.model_fields.keys() - set(_META)
    if args.keys() - allowed:
        raise _Issue(f"{name}.args.unexpected_field")
    fields = {key: request[key] for key in _META if key in request} | args
    remaining = MAX_BYTES
    for key, value in fields.items():
        remaining = _check_json(value, f"{name}.{key}", 1 if key in _META else 2, remaining)
    try:
        normalized = model.model_validate(fields).model_dump()
    except ValidationError as exc:
        # Never propagate a nested key, input, validator message or arbitrary exception text.
        error = exc.errors(include_input=False, include_context=False, include_url=False)[0]
        key = error["loc"][0]
        if key not in model.model_fields:
            raise _Issue(f"{name}.args.invalid") from None
        reason = {
            "missing": "required",
            "string_pattern_mismatch": "invalid_format",
            "string_type": "expected_string",
            "dict_type": "expected_object",
            "int_type": "expected_integer",
        }.get(error["type"], "invalid")
        if key in ("x", "y", "radius") and reason != "required":
            reason = "expected_number"
        raise _Issue(f"{name}.{key}.{reason}") from None
    envelope = {key: normalized.pop(key) for key in _META}
    result = dict(**envelope, tool=name, args=normalized)
    if len(canonical(result)) > MAX_BYTES:
        raise _Issue(f"{name}.request.too_large")
    return result


def validate(request: dict) -> dict:
    """Normalize exactly one envelope. No dispatch, ledger access or budget changes."""
    try:
        return _normalize(request)
    except _Issue:
        raise
    except Exception:
        raise ValueError("request.fields.invalid") from None


class _Transport(FastMCP):
    def __init__(self, dispatch):
        self._dispatch = dispatch
        super().__init__(
            "CopperLoop Continuity",
            log_level="ERROR",
            instructions="Begin with brief. Retain the verified head outside the session. "
            "If a reply is lost, reconcile the original operation before continuing.",
        )

    async def list_tools(self) -> list[types.Tool]:
        return [
            types.Tool(
                name=name,
                description=description,
                inputSchema=model.model_json_schema(),
                outputSchema={"type": "object"},
            )
            for name, (model, description) in _TOOLS.items()
        ]

    async def call_tool(self, name, arguments) -> dict:
        # Take the raw MCP arguments before FastMCP can coerce a JSON string
        # into a nested object or drop extra fields.
        try:
            if type(arguments) is not dict:
                raise _Issue("request.args.expected_object")
            args = arguments.copy()
            meta = {key: args.pop(key) for key in _META if key in args}
            request = validate(dict(**meta, tool=name, args=args))
        except _Issue as exc:
            raise ToolError(str(exc)) from None
        except Exception:
            raise ToolError("request.fields.invalid") from None

        # The commit may already exist even if dispatch fails. Never retry here.
        try:
            reply = self._dispatch(request)
        except Exception:
            raise ToolError("protocol_error.dispatch.failed") from None
        try:
            if type(reply) is not dict:
                raise ValueError
            _check_json(reply, "reply", 0, None)
        except Exception:
            raise ToolError("protocol_error.reply.invalid") from None
        return reply


def build(dispatch: Callable[[dict], dict]) -> FastMCP:
    """Build a stdio adapter for one synchronous controller callback."""
    if not callable(dispatch):
        raise TypeError("protocol_error.dispatch.expected_callable")
    return _Transport(dispatch)
