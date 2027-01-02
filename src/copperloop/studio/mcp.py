"""Strict stdio tool adapter. The injected session owns every business operation."""

from collections.abc import Callable
from typing import Annotated, Literal

from mcp import types
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError, WithJsonSchema

_Object = Annotated[dict[str, JsonValue], WithJsonSchema({"type": "object"})]
_Number = Annotated[int | float, WithJsonSchema({"type": "number"})]


class _Empty(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class _Window(_Empty):
    x: _Number
    y: _Number
    radius: _Number
    offset: int = 0
    limit: int = 32


class _Revision(_Empty):
    revision: int


class _Proposal(_Empty):
    design: _Object
    revision: int


class _Edit(_Revision):
    values: dict[str, str]


class _Test(_Revision):
    plan: _Object


class _Receipt(_Empty):
    ok: bool
    revision: int
    state: str
    remaining: int
    head: Annotated[str, Field(pattern=r"^[a-fA-F0-9]{64}$")] | None = None


class _Success(_Receipt):
    ok: Literal[True]
    result: _Object


class _Failure(_Receipt):
    ok: Literal[False]
    error: str


_TOOLS = {
    "brief": (_Empty, "Read the task, design format, limits and default_plan for self_test."),
    "anchors": (_Empty, "List original /LED_PWM and GND pads, vias and track endpoints."),
    "window": (
        _Window,
        "Inspect source geometry in the square centred on (x, y), in mm. "
        "Use a radius up to 15 mm and a page size of 1 to 64. Follow next_offset for more. "
        "Bounds are approximate and do not certify clearance.",
    ),
    "draft": (_Empty, "Read the current draft and revision before making changes."),
    "propose": (
        _Proposal,
        "Propose a complete design object with parts and tracks at the current revision.",
    ),
    "edit": (
        _Edit,
        "Change values of existing passive parts only. Map their references to value strings "
        "and pass the current revision.",
    ),
    "self_test": (
        _Test,
        "Check the current revision with a plan object. You may pass default_plan from brief.",
    ),
    "submit": (
        _Revision,
        "Submit the current revision for separate review. Approval and export remain external.",
    ),
}


class _Studio(FastMCP):
    # Validate the original wire arguments before SDK conveniences can parse a
    # JSON string as an object or ignore unexpected keyword arguments.
    def __init__(self, call):
        self._dispatch = call
        super().__init__(
            "CopperLoop Studio",
            log_level="ERROR",
            instructions="Start with brief. Use the latest revision and track the remaining budget.",
        )

    async def list_tools(self) -> list[types.Tool]:
        return [
            types.Tool(
                name=name,
                description=description,
                inputSchema=model.model_json_schema(),
                outputSchema={
                    "type": "object",
                    "oneOf": [_Success.model_json_schema(), _Failure.model_json_schema()],
                },
            )
            for name, (model, description) in _TOOLS.items()
        ]

    async def call_tool(self, name, arguments) -> dict:
        if name not in _TOOLS:
            raise ToolError("unknown_studio_tool")
        model, _ = _TOOLS[name]
        try:
            args = model.model_validate(arguments).model_dump()
        except ValidationError:
            raise ToolError("invalid_studio_arguments") from None

        # One synchronous dispatch. Never retry a failed call that might have
        # committed a revision or already consumed a budget unit.
        try:
            reply = self._dispatch(name, args)
        except Exception:
            raise ToolError("studio_callback_failed") from None
        if (
            type(reply) is not dict
            or type(reply.get("ok")) is not bool
            or ("head" in reply and reply["head"] is None)
        ):
            raise ToolError("invalid_studio_response")
        receipt = _Success if reply["ok"] else _Failure
        try:
            return receipt.model_validate(reply).model_dump(exclude_unset=True)
        except ValidationError:
            raise ToolError("invalid_studio_response") from None


def build(call: Callable[[str, dict], dict]) -> FastMCP:
    """Bind a synchronous session callback. The host starts .run(transport="stdio")."""
    if not callable(call):
        raise TypeError("expected_studio_callback")
    return _Studio(call)
