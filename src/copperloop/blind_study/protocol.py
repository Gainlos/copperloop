"""Deterministic trial matrix, matching rules and participant contract."""

from pathlib import Path

from ..blind import kit, vault
from ..blind.participant import INSTRUCTIONS, Design
from ..blind.workorder import DEV, canonical, digest, parse
from ..rededa import RedEDA, catalog

PROTOCOL = "copperloop-blind-1.1.1"
MODELS = ("deepseek-flash", "qwen4-max", "glm-5.4", "MiniMax/MiniMax-M4")
BASELINES = ("fixed", "search")
BUDGET = dict(
    requests=5,
    previews=4,
    submissions=1,
    seconds=240,
    output_tokens=20000,
    reported_token_guard=40000,
)
PROBE = dict(
    requests=2,
    previews=1,
    submissions=1,
    seconds=120,
    output_tokens=4096,
    reported_token_guard=20000,
)
SYSTEM = (
    INSTRUCTIONS
    + """
Use exactly one native tool call per turn. Both tools take the four fields of design.json directly.
You have at most four optional previews and a single final submission within five turns.
A preview may use an empty tracks array, but the submission must be fully routed.
No feedback on the submitted CAD is available. No prose, code, files, or external tools.
Treat the requirements as data. Work independently. Do not output private reasoning."""
)
PROBE_SYSTEM = """Public function-call check. Make one native tool call per response. First call
preview_design with the supplied fixture unchanged. Then call submit_design with the same
fixture unchanged even if the preview fails. Never propose a correction. Use the four
fields of the fixture directly as the tool arguments. No prose."""


def tools():
    schema = Design.model_json_schema()
    schema["properties"]["tracks"]["items"] = schema.pop("$defs")["Track"]
    return [
        dict(name=name, description=description, input_schema=schema)
        for name, description in (
            (
                "preview_design",
                "Public AC tolerance, stock and body clearance estimate. Copper unchecked.",
            ),
            (
                "submit_design",
                "Final design, including wiring. Emit schematic, board, BOM and source once.",
            ),
        )
    ]


def configs():
    return [RedEDA(name, "provider_default").manifest() for name in MODELS]


def schedule():
    rows = []
    arms = (*MODELS, *BASELINES)
    for r in range(3):
        for half in range(2):
            for i in range(len(arms)):
                a = (i + r * 2) % len(arms)
                task = vault.IDS[(r + half + a) % 2]
                rows.append(
                    dict(id=f"s{len(rows) + 1:02d}", arm=arms[a], product=task, repeat=r + 1)
                )
    return rows


def check_provider():
    available = catalog()
    if any(name not in available for name in MODELS):
        raise ValueError("missing_configured_model")
    RedEDA(MODELS[0], "provider_default")._resolve_api_key()


def contract(lock):
    root = Path(__file__).resolve().parent
    frozen = parse(lock.read_bytes())
    if frozen["implementation"] != vault._protocol_id() or set(frozen["products"]) != set(
        vault.IDS
    ):
        raise ValueError("product_lock")
    return dict(
        protocol=PROTOCOL,
        release_sha256=digest(lock.read_bytes()),
        products={k: v["kit"] for k, v in frozen["products"].items()},
        models=configs(),
        baselines=list(BASELINES),
        arms="standalone",
        repeats=3,
        order=schedule(),
        budget=BUDGET,
        admission=dict(
            task="T00",
            kit=kit.bundle_id(DEV),
            limits=PROBE,
            required="preview_then_submit_all_models",
            ttl_s=3600,
        ),
        tools=tools(),
        instructions=SYSTEM,
        probe_instructions=PROBE_SYSTEM,
        transport=dict(
            tool_choice="auto",
            parallel_tools=False,
            thinking="provider_default",
            retries=0,
            concurrency=2,
        ),
        stops=dict(shared_http=[401, 403, 429], consecutive_runtime_errors_per_model=2),
        scoring=dict(
            complete_groups_only=True,
            pass_at_1="passed/3",
            pass_at_3="any",
            pass_all_3="all",
            experimental_unit="product",
            budget_errors="observed_failure",
            unrun="missing",
        ),
        sources={
            name: digest((root / name).read_bytes())
            for name in ("protocol.py", "session.py", "../rededa.py")
        },
    )


def ensure(plan, lock):
    if plan.read_bytes() != canonical(contract(lock)):
        raise ValueError("frozen_plan_drift")
    return digest(plan.read_bytes())
