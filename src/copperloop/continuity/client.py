"""Single-writer client. Persist each send reservation before handing it to the transport."""

import re
from copy import deepcopy

from ..blind.workorder import canonical, digest
from ..studio.tools import MAX
from . import transport

MAX_SENDS = 3
_VERSION = "copperloop-continuity-client-1"
_RECEIPT = {"session", "op_id", "previous", "request_sha256", "sequence", "response", "head"}
_SNAPSHOT = {"version", "session", "head", "confirmed", "revision", "submitted", "pending", "sent"}


def _need(ok, code):
    if not ok:
        raise ValueError(code)


def _fingerprint(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


def _fields(data, names):
    return type(data) is dict and all(type(key) is str for key in data) and data.keys() == names


def _response(data, request, revision, sequence):
    """Check Dialogue.call's public state transition, without rerunning the operation."""
    _need(type(data) is dict and type(data.get("ok")) is bool, "receipt_response")
    ok = data["ok"]
    fields = {"ok", "state", "remaining", "revision", "result" if ok else "error"}
    _need(_fields(data, fields), "receipt_response")
    if ok:
        _need(type(data["result"]) is dict, "receipt_result")
        if "revision" in request["args"]:
            _need(request["args"]["revision"] == revision, "receipt_stale_revision")
        if request["tool"] in ("edit", "propose"):
            revision += 1
    else:
        error = data["error"]
        _need(
            type(error) is str
            and error.isidentifier()
            and len(error) < 64
            and error not in {"already_submitted", "budget_exhausted"},
            "receipt_error",
        )
    submitted = ok and request["tool"] == "submit"
    _need(data["state"] == ("submitted" if submitted else "editing"), "receipt_state")
    _need(type(data["revision"]) is int and data["revision"] == revision, "receipt_revision")
    _need(type(data["remaining"]) is int and data["remaining"] == MAX - sequence, "receipt_budget")
    return revision, submitted


class Client:
    """One outstanding operation. A lost response never implies a failed commit."""

    def __init__(self, session: str):
        _need(_fingerprint(session), "invalid_session")
        self._session = self._head = session
        self._confirmed = {}  # Operation ID -> reserved sends including any retries.
        self._revision = 0
        self._submitted = False
        self._pending = None
        self._sent = 0

    @property
    def session(self):
        return self._session

    @property
    def head(self):
        return self._head

    @property
    def sequence(self):
        return len(self._confirmed)

    @property
    def attempts(self):
        return sum(self._confirmed.values()) + self._sent

    @property
    def pending(self):
        return deepcopy(self._pending)

    def prepare(self, op_id: str, tool: str, args: dict) -> dict:
        _need(self._pending is None, "operation_pending")
        _need(not self._submitted and self.sequence < MAX, "session_closed")
        envelope = transport.validate(
            dict(session=self.session, op_id=op_id, previous=self.head, tool=tool, args=args)
        )
        _need(op_id not in self._confirmed, "op_id_reused")
        self._pending = envelope
        return self.pending

    def send(self) -> dict:
        """Reserve one transmission. No automatic I/O, retries or replacement ID."""
        _need(self._pending is not None, "no_pending")
        _need(self._sent < MAX_SENDS, "send_limit")
        self._sent += 1
        return self.pending

    def accept(self, reply: dict) -> dict:
        """Confirm a single recorded call, including a charged business rejection."""
        request = self._pending
        _need(request is not None and self._sent > 0, "no_outstanding_send")
        if _fields(reply, {"error"}) and type(reply["error"]) is str:
            raise ValueError("protocol_rejected")
        _need(_fields(reply, _RECEIPT), "receipt_fields")
        transport._check_json(reply, "receipt", 0, None)
        for field in ("session", "op_id", "previous"):
            _need(reply[field] == request[field], f"receipt_{field}")
        _need(reply["request_sha256"] == digest(canonical(request)), "receipt_request")
        sequence = reply["sequence"]
        _need(type(sequence) is int and sequence == self.sequence + 1, "receipt_sequence")
        body = {key: value for key, value in reply.items() if key != "head"}
        _need(reply["head"] == digest(canonical(body)), "receipt_head")
        revision, submitted = _response(reply["response"], request, self._revision, sequence)
        response = deepcopy(reply["response"])
        # Only the verified transition changes the externally retained state.
        self._head = reply["head"]
        self._revision, self._submitted = revision, submitted
        self._confirmed[request["op_id"]] = self._sent
        self._pending, self._sent = None, 0
        return response

    def snapshot(self) -> dict:
        """Keep the latest digest(canonical(snapshot)) in a separate trusted checkpoint."""
        return dict(
            version=_VERSION,
            session=self.session,
            head=self.head,
            confirmed=self._confirmed.copy(),
            revision=self._revision,
            submitted=self._submitted,
            pending=self.pending,
            sent=self._sent,
        )

    @classmethod
    def restore(cls, snapshot: dict, expected: str):
        """Require the latest external snapshot digest, even when the head is unchanged."""
        _need(_fields(snapshot, _SNAPSHOT) and _fingerprint(expected), "snapshot_fields")
        try:
            checksum = digest(canonical(snapshot))
        except (TypeError, ValueError, OverflowError, RecursionError):
            raise ValueError("snapshot_invalid") from None
        _need(checksum == expected, "snapshot_mismatch")
        _need(snapshot["version"] == _VERSION, "snapshot_version")
        client = cls(snapshot["session"])
        confirmed = snapshot["confirmed"]
        _need(
            type(confirmed) is dict
            and len(confirmed) <= MAX
            and all(
                type(key) is str
                and re.fullmatch(r"[A-Za-z0-9_-]{1,48}", key)
                and type(count) is int
                and 1 <= count <= MAX_SENDS
                for key, count in confirmed.items()
            ),
            "snapshot_confirmed",
        )
        client._confirmed = confirmed.copy()
        head = snapshot["head"]
        _need(_fingerprint(head) and (head != client.session) == bool(confirmed), "snapshot_head")
        client._head = head
        rev, closed = snapshot["revision"], snapshot["submitted"]
        _need(
            type(closed) is bool and type(rev) is int and 0 <= rev <= client.sequence - int(closed),
            "snapshot_state",
        )
        client._revision, client._submitted = rev, closed
        pending, sent = snapshot["pending"], snapshot["sent"]
        _need(type(sent) is int and 0 <= sent <= MAX_SENDS, "snapshot_attempts")
        if pending is not None:
            normalized = transport.validate(pending)
            client.prepare(normalized["op_id"], normalized["tool"], normalized["args"])
            _need(canonical(client.pending) == canonical(pending), "snapshot_pending")
        else:
            _need(sent == 0, "snapshot_attempts")
        client._sent = sent
        return client
