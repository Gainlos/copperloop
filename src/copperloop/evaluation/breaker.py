"""Offline circuit breaker for live evaluation sessions."""

import re
from collections import deque

REASON_AUTH = "auth_failure"
REASON_HTTP = "http_error"
REASON_MALFORMED_TRANSPORT = "malformed_transport"
REASON_CONSECUTIVE_MODEL = "consecutive_model_failure"
REASON_CLUSTER = "failure_cluster"

REASONS = frozenset(
    {
        REASON_AUTH,
        REASON_HTTP,
        REASON_MALFORMED_TRANSPORT,
        REASON_CONSECUTIVE_MODEL,
        REASON_CLUSTER,
    }
)

_HTTP_ERROR_RE = re.compile(r"\bHTTP(?:\s+status)?\s*[:=]?\s*([45]\d{2})\b", re.IGNORECASE)
_AUTH_RE = re.compile(
    r"\b(?:api[ _-]?key|unauthori[sz]ed|authentication|auth(?:[ _-]?fail\w*)?|forbidden)\b",
    re.IGNORECASE,
)
_MALFORMED_RE = re.compile(
    r"(?:"
    r"invalid\s+json|jsondecodeerror|unexpected\s+payload|malformed|"
    r"missing\s+content\s+blocks|invalid\s+content\s+block|invalid\s+text\s+block|"
    r"missing\s+usage\s+metadata|missing\s+valid\s+token\s+counts"
    r")",
    re.IGNORECASE,
)
_HTTP_200_MISSING_TEXT_RE = re.compile(
    r"missing\s+text\b.*HTTP\s+200|HTTP\s+200.*missing\s+text\b", re.IGNORECASE
)


def _is_local_control(row: dict) -> bool:
    if row.get("provider") == "local" or row.get("api_protocol") == "local":
        return True
    arm = row.get("arm")
    if arm is not None and arm not in ("agent", "hybrid"):
        return True
    return row.get("model") in ("naive", "solver")


def _has_submissions(row: dict) -> bool:
    attempts = row.get("attempts")
    if isinstance(attempts, list) and len(attempts) > 0:
        return True
    submissions = row.get("submissions")
    return bool(
        isinstance(submissions, int) and not isinstance(submissions, bool) and submissions > 0
    )


def _classify_hard_runtime(runtime) -> str | None:
    if not isinstance(runtime, str) or not runtime.strip():
        return None
    if _HTTP_200_MISSING_TEXT_RE.search(runtime):
        return None
    http_match = _HTTP_ERROR_RE.search(runtime)
    if http_match:
        code = int(http_match.group(1))
        return REASON_AUTH if code in (401, 403) else REASON_HTTP
    if _AUTH_RE.search(runtime):
        return REASON_AUTH
    if _MALFORMED_RE.search(runtime):
        return REASON_MALFORMED_TRANSPORT
    return None


class Breaker:
    """Sticky global stop rule for live evaluation session rows."""

    def __init__(self) -> None:
        self.reason: str | None = None
        self._model_streak: dict[str, int] = {}
        self._recent: deque[bool] = deque(maxlen=5)

    def observe(self, row: dict) -> str | None:
        if self.reason is not None:
            return self.reason
        if _is_local_control(row):
            return None

        hard = _classify_hard_runtime(row.get("runtime"))
        if hard is not None:
            self.reason = hard
            return self.reason

        status = row.get("status")
        has_submissions = _has_submissions(row)
        is_generic_failure = status == "runtime_error" or (
            status == "budget_exhausted" and not has_submissions
        )

        model = row.get("model")
        key = model if isinstance(model, str) else ""
        if is_generic_failure:
            self._model_streak[key] = self._model_streak.get(key, 0) + 1
        else:
            self._model_streak[key] = 0

        self._recent.append(is_generic_failure)

        if self._model_streak[key] >= 2:
            self.reason = REASON_CONSECUTIVE_MODEL
            return self.reason

        if sum(self._recent) >= 4:
            self.reason = REASON_CLUSTER
            return self.reason

        return None
