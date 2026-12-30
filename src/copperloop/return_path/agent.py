"""An opt-in open waypoint task. No reference solutions are included in the observation."""

import asyncio
import json
from time import monotonic

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_ai import Agent, ToolOutput, UsageLimits

from .fixtures import (
    ANCHORS,
    ENDS,
    LAYER,
    LIMIT,
    MARGIN,
    MAX_ATTEMPTS,
    PLANE,
    SIGNAL,
    WIDTH,
    WINDOW,
)

INSTRUCTIONS = """Route the signal on F.Cu between the two given pad centres, in order.
Call submit_route with intermediate waypoints only, not the two terminals. No candidate
routes are provided. Units are mm. Positive y goes down. Each segment must be horizontal,
vertical or 45 degrees. Do not branch or self-intersect. Respect the length and window.
The adjacent ground plane must support the full centreline plus the specified radius.
Windows and voids are [left,top,right,bottom]. Avoid all voids including floating copper
inside them. The reference is the single filled component reaching both ground pins.
On a failed grade, change your plan using the measured feedback. No explanations."""


class Point(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    x: float = Field(ge=WINDOW[0], le=WINDOW[2])
    y: float = Field(ge=WINDOW[1], le=WINDOW[3])


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    waypoints: list[Point] = Field(max_length=16)

    def points(self):
        return [
            list(ENDS[0]),
            *[[round(p.x, 3), round(p.y, 3)] for p in self.waypoints],
            list(ENDS[1]),
        ]

    @model_validator(mode="after")
    def distinct(self):
        pts = list(map(tuple, self.points()))
        if len(set(pts)) != len(pts):
            raise ValueError("Do not duplicate pads or waypoints")
        return self


def observation(case):
    return dict(
        signal=SIGNAL,
        pads=[list(p) for p in ENDS],
        width_mm=WIDTH,
        window=list(WINDOW),
        limit_mm=LIMIT,
        reference_layer=LAYER,
        net=PLANE,
        ground_pins=[list(p) for p in ANCHORS],
        reference_bounds=[101, 81, 147, 109],
        voids=[list(r) for r in case.holes],
        floating_copper=list(case.island) if case.island else None,
        required_radius_mm=MARGIN,
    )


def feedback(trial):
    return {k: trial[k] for k in ("proposed", "checks", "metrics", "errors", "opens", "score")}


async def propose(model, case, history):
    planner = Agent(
        model,
        instructions=INSTRUCTIONS,
        output_type=ToolOutput(Plan, name="submit_route"),
        retries=1,
    )
    request = dict(
        board=observation(case),
        prior=[feedback(t) for t in history],
        remaining=MAX_ATTEMPTS - len(history),
    )
    start = monotonic()
    result = await asyncio.wait_for(
        planner.run(json.dumps(request), usage_limits=UsageLimits(request_limit=2)), timeout=90
    )
    usage = result.usage
    return result.output.points(), dict(
        requests=usage.requests,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        elapsed_s=round(monotonic() - start, 3),
    )
