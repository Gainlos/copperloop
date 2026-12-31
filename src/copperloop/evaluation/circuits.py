"""Per-model circuit breakers with global stop only for shared auth/rate limits."""

from .breaker import (
    _HTTP_ERROR_RE,
    REASON_AUTH,
    REASON_HTTP,
    Breaker,
    _classify_hard_runtime,
    _is_local_control,
)


def _is_global(reason: str, runtime: object) -> bool:
    if reason == REASON_AUTH:
        return True
    if reason == REASON_HTTP and isinstance(runtime, str):
        match = _HTTP_ERROR_RE.search(runtime)
        return bool(match and match.group(1) == "429")
    return False


class Circuits:
    """Isolates per-model Breaker state; trips globally only on auth or HTTP 429."""

    def __init__(self) -> None:
        self.stopped: dict[str, str] = {}
        self.global_reason: str | None = None
        self._breakers: dict[str, Breaker] = {}

    def blocked(self, model: str) -> bool:
        return self.global_reason is not None or model in self.stopped

    def observe(self, row: dict) -> str | None:
        if _is_local_control(row):
            return None
        model = row.get("model")
        key = model if isinstance(model, str) else ""
        if key in self.stopped:
            if self.global_reason is None:
                hard = _classify_hard_runtime(row.get("runtime"))
                if hard is not None and _is_global(hard, row.get("runtime")):
                    self.global_reason = hard
                    return hard
            return None
        breaker = self._breakers.get(key)
        if breaker is None:
            breaker = Breaker()
            self._breakers[key] = breaker
        reason = breaker.observe(row)
        if reason is None:
            return None
        self.stopped[key] = reason
        if self.global_reason is None and _is_global(reason, row.get("runtime")):
            self.global_reason = reason
        return reason
