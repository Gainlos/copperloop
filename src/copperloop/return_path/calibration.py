"""Deterministic physical baselines on the public return-path inputs."""

from copy import deepcopy
from pathlib import Path
from statistics import mean

from shapely import LineString, box
from shapely.errors import GEOSException

from ..trial import kicad_version
from .agent import Plan, observation
from .audit import audit, check_trial, plane_matches, require
from .fixtures import CASES, export
from .geometry import restore
from .study import measure

PROTOCOL = "return-path-calibration-0.8.1"
POLICIES = ("straight", "grid", "archived_model")
USAGE_KEYS = ("input_tokens", "output_tokens", "requests", "elapsed_s")


def grid(observation):
    """X-monotone 1 mm grid. Prefer fewer diagonals, then fewer bends.
    Geometry comes exclusively from the public task. No reference paths or grades.
    """
    (x0, y0), (x1, y1) = observation["pads"]
    left, top, right, bottom = observation["window"]
    assert left <= x0 < x1 <= right
    radius = observation["required_radius_mm"]
    allowed = box(*observation["reference_bounds"]).buffer(-radius)
    holes = [box(*coords) for coords in observation["voids"]]
    # Each state is y and last slope. All paths have x1-x0 edges.
    states = {(y0, None): (0, 0, [(x0, y0)])}
    for x in range(x0, x1):
        nxt = {}
        for (y, last), (diagonals, bends, points) in states.items():
            for dy in (-1, 0, 1):
                z = y + dy
                if not top <= z <= bottom:
                    continue
                target = (x + 1, z)
                segment = LineString([(x, y), target])
                if not allowed.covers(segment) or any(segment.distance(h) < radius for h in holes):
                    continue
                turns = last is not None and last != dy
                path = points + [target] if last != dy else points[:-1] + [target]
                candidate = (diagonals + abs(dy), bends + turns, path)
                if (z, dy) not in nxt or candidate < nxt[z, dy]:
                    nxt[z, dy] = candidate
        states = nxt
    solutions = [v for (y, _), v in states.items() if y == y1]
    if not solutions:
        return None
    points = min(solutions)[2]
    if len(points) > 18 or LineString(points).length > observation["limit_mm"]:
        return None
    return [list(p) for p in points]


def _validate_data(data):
    audit(data)
    cases = data["cases"]
    require(isinstance(cases, dict) and set(cases) == set(CASES), "full case set")
    for key in CASES:
        rows = cases[key]["attempts"]
        require(bool(rows) and rows[0]["passed"] is True, f"successful first attempt for {key}")


def _decisions(case, archived):
    obs = observation(case)
    grid_points = grid(obs)
    require(grid_points is not None, f"No grid baseline for {case.title}")
    return dict(
        straight=[list(p) for p in obs["pads"]],
        grid=grid_points,
        archived_model=[list(p) for p in archived["proposed"]],
    )


def _summary(trials):
    if any(t["metrics"] is None for t in trials):
        raise ValueError("Calibration trial has no measurements")
    return dict(
        n=len(trials),
        passed=sum(t["passed"] for t in trials),
        drc_clean=sum(t["errors"] == t["opens"] == 0 for t in trials),
        mean_length_mm=round(mean(t["metrics"]["length_mm"] for t in trials), 6),
        mean_bends=round(mean(len(t["proposed"]) - 2 for t in trials), 6),
        mean_edge_distance_mm=round(mean(t["metrics"]["edge_distance_mm"] for t in trials), 6),
    )


def _agent_usage(usages, model):
    return dict(
        model=model,
        **{k: round(sum(usage[k] for usage in usages), 3) for k in USAGE_KEYS},
    )


def calibrate(root: Path, data: dict) -> dict:
    """Replay straight, 1 mm grid and archived-model routes with fresh KiCad exports."""
    _validate_data(data)
    version = kicad_version()
    require(version == data["kicad"], "KiCad version differs from archive")
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    decisions = {}
    cases = {}
    usages = []
    for key, case in CASES.items():
        archived = data["cases"][key]["attempts"][0]
        obs = observation(case)
        require(obs == data["cases"][key]["observation"], "case observation")
        decision = _decisions(case, archived)
        decisions[key] = decision
        before = export(case, root / key)
        plane = None
        trials = {}
        for policy in POLICIES:
            points = decision[policy]
            plan = Plan(waypoints=[dict(x=x, y=y) for x, y in points[1:-1]])
            require(plan.points() == points, f"{key} {policy} waypoint precision")
            measured_plane, trial = measure(before, root / key / policy, plan.points())
            require(measured_plane == data["cases"][key]["plane"], f"{key} {policy} plane")
            require(plane_matches(case, restore(measured_plane)), f"{key} {policy} geometry")
            if plane is None:
                plane = measured_plane
            require(measured_plane == plane, f"{key} {policy} changed plane")
            if policy == "archived_model":
                expected = {k: v for k, v in archived.items() if k != "usage"}
                require(trial == expected, f"{key} archived_model trial differs")
            trials[policy] = deepcopy(trial)
        usage = deepcopy(archived["usage"])
        usages.append(usage)
        cases[key] = dict(
            observation=deepcopy(obs),
            plane=deepcopy(plane),
            usage=usage,
            trials=trials,
        )
    policies = {
        policy: _summary([cases[key]["trials"][policy] for key in CASES]) for policy in POLICIES
    }
    return dict(
        protocol=PROTOCOL,
        kicad=version,
        decisions=decisions,
        cases=cases,
        policies=policies,
        agent_usage=_agent_usage(usages, data["model"]),
    )


def _check(result, data):
    require(isinstance(result, dict), "calibration result")
    require(result.get("protocol") == PROTOCOL, "protocol")
    require(result.get("kicad") == data["kicad"], "KiCad version")
    require(set(result.get("cases", {})) == set(CASES), "calibration cases")
    require(set(result.get("decisions", {})) == set(CASES), "calibration decisions")
    require(set(result.get("policies", {})) == set(POLICIES), "calibration policies")
    expected_usage = []
    all_trials = {policy: [] for policy in POLICIES}
    for key, case in CASES.items():
        archived = data["cases"][key]["attempts"][0]
        obs = observation(case)
        expected_decision = _decisions(case, archived)
        case_result = result["cases"][key]
        require(isinstance(case_result, dict), f"{key} result")
        require(case_result.get("observation") == obs, f"{key} observation")
        require(result["decisions"][key] == expected_decision, f"{key} decisions")
        plane = case_result.get("plane")
        require(plane == data["cases"][key]["plane"], f"{key} plane differs from data")
        copper = restore(plane)
        require(plane_matches(case, copper), f"{key} plane geometry")
        trials = case_result.get("trials")
        require(isinstance(trials, dict) and set(trials) == set(POLICIES), f"{key} trials")
        for policy in POLICIES:
            trial = trials[policy]
            require(isinstance(trial, dict) and "usage" not in trial, f"{key} {policy} trial")
            check_trial(trial, copper, expected_decision[policy])
            require(trial["proposed"] == expected_decision[policy], f"{key} {policy} proposal")
            if policy == "archived_model":
                expected = {k: v for k, v in archived.items() if k != "usage"}
                require(trial == expected, f"{key} archived_model differs from data")
            all_trials[policy].append(trial)
        require(case_result.get("usage") == archived["usage"], f"{key} usage")
        expected_usage.append(archived["usage"])
    computed_policies = {policy: _summary(all_trials[policy]) for policy in POLICIES}
    require(result["policies"] == computed_policies, "policy summaries")
    require(
        result.get("agent_usage") == _agent_usage(expected_usage, data["model"]),
        "agent usage",
    )
    return result


def check_calibration(result: dict, data: dict) -> dict:
    """Validate a saved calibration offline against the frozen archive."""
    try:
        _validate_data(data)
        return _check(result, data)
    except (KeyError, TypeError, IndexError, AttributeError, ArithmeticError, GEOSException) as exc:
        raise ValueError("Malformed calibration result") from exc
