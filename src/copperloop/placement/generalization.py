"""Frozen source-board search preferences. Never import source poses or holdout trials."""

from dataclasses import asdict

from ..real.sources import PLACEMENT_SOURCES
from .dataset import TRADE, TradeGoal
from .fixtures import HOLDOUT
from .memory import Seed
from .search import solve_goal
from .trade import brief

DATASET = "placement-generalization-0.6.0"
DEVELOPMENT = "placement-adaptive-0.5.9"
ARCHIVE = "10a1f2b7865d8ce011a87dd107ab4c7a034b50b161064fb9ed3f743f53292900"

# First global submission of each of the first two cold runs, regardless of outcome.
# Keep the original ordering and duplicates. Do not carry lengths or reference names.
PREFERENCES = {
    "P10": (("balanced", 2.5, 2, 1), ("shortest", 4, 2, 2)),
    "P11": (("balanced", 1, 5, 2), ("balanced", 1, 5, 3)),
    "P12": (("balanced", 3, 1, 1), ("shortest", 5, 0, 0)),
    "P13": (("balanced", 0, 4.8, 0), ("balanced", 1, 5, 2)),
}


def recipes(task):
    return [
        dict(
            case=key,
            repeat=i,
            mode="agent_cold",
            attempt=1,
            goal=dict(objective=name, compact=c, separate=s, spread=p),
        )
        for key, choices in PREFERENCES.items()
        if TRADE[key].profile != task.profile
        for i, (name, c, s, p) in enumerate(choices, 1)
    ]


def split(keys):
    return dict(
        development=dict(board="stm32", sha256=ARCHIVE),
        boards={HOLDOUT[k].board: PLACEMENT_SOURCES[HOLDOUT[k].board] for k in keys},
        briefs={
            k: dict(**asdict(HOLDOUT[k]), trade=brief(HOLDOUT[k]), recipes=recipes(HOLDOUT[k]))
            for k in keys
        },
    )


def project_seeds(task, view):
    """Rebuild on displaced public geometry alone. Each search starts empty."""
    result = []
    for r in recipes(task):
        goal = TradeGoal(scope="global", **r["goal"])
        result.append(
            Seed(
                case=r["case"],
                mode=f"{r['mode']}_r{r['repeat']}",
                attempt=r["attempt"],
                plan=solve_goal(view, goal, []),
            )
        )
    return result


def check_inputs(task, evidence):
    """Check local constraints and regenerate projected candidates before scoring."""
    view = evidence["observation"]
    if (
        view["trade"] != brief(task)
        or view["window"] != list(task.window)
        or view["edge_mm"] != task.edge_mm
        or list(view["moving"]) != task.refs
        or [{k: v for k, v in link.items() if k != "net"} for link in view["links"]]
        != [asdict(link) for link in task.links]
        or evidence["initial"]["plan"] != task.initial().model_dump(mode="json")
        or not evidence["initial"]["legal"]
        or evidence["initial"]["passed"]
        or not all(evidence["reference"]["checks"].values())
    ):
        raise ValueError("Inconsistent held-out brief or controls")
    return project_seeds(task, view)
