"""Turn-local, opt-in recovery of a single explicitly prepared GIF."""
from collections import OrderedDict
from dataclasses import dataclass, field
import hashlib
import logging
import re
from threading import Lock
from time import monotonic

from .stale_media import (DELIVERY_TOOLS, candidate_from_result, exact_fingerprint,
                          fingerprint, history_snapshot, resend_request, strip_stale)

log = logging.getLogger(__name__)
MAX_TURNS = 256
MAX_TURN_SELECTIONS = 256
TTL = 6 * 3600
# Never add a GIF to a silence marker, existing media, or link-only reply.
MEDIA = re.compile(r"!\[|<img\b|\bMEDIA:|https?://\S+\.gif\b", re.I)
SILENCE = re.compile(r"^[\s\[\]*_`.!-]*(?:no[_ ]reply|silent|no[_ ]response|静默|沉默|审核|\(empty\))[\s\[\]*_`.!-]*$", re.I)


@dataclass
class Turn:
    created: float
    candidate: tuple[str, str] | None = None
    ambiguous: bool = False
    eligible: bool = False
    final_digest: bytes | None = None
    historical: set = field(default_factory=set)
    authorized: dict = field(default_factory=dict)
    denied: set = field(default_factory=set)
    guard: bool = False
    selection_count: int = 0
    overflow: bool = False
    resend_unresolved: bool = False


def identity(session_id, turn_id):
    if isinstance(session_id, str) and session_id and isinstance(turn_id, str) and turn_id:
        return session_id, turn_id
    return None


def digest(text):
    if not isinstance(text, str) or not text.strip():
        return None
    return hashlib.sha256(text.strip().encode("utf-8")).digest()


class AttachmentRecovery:
    def __init__(self, ctx):
        self.ctx = ctx
        self.lock = Lock()
        self.turns = OrderedDict()

    def enabled(self):
        return self.ctx.get_config("auto_attach_enabled", False) is True

    def guard_enabled(self):
        return self.ctx.get_config("stale_gif_guard_enabled", False) is True

    def begin(self, session_id="", turn_id="", platform="", parent_session_id="",
              conversation_history=None, user_message=None, **_):
        key = identity(session_id, turn_id)
        if key is None or platform != "telegram" or parent_session_id:
            return
        guard = self.guard_enabled()
        if not guard and not self.enabled():
            return
        historical, allowed = history_snapshot(conversation_history, user_message) if guard else (set(), {})
        unresolved = guard and resend_request(user_message, historical) and not any(allowed.values())
        now = monotonic()
        with self.lock:
            for k in list(self.turns):
                if now - self.turns[k].created > TTL:
                    self.turns.pop(k)
            while len(self.turns) >= MAX_TURNS:
                self.turns.popitem(last=False)
            self.turns[key] = Turn(now, historical=historical, authorized=allowed, guard=guard,
                                   resend_unresolved=unresolved)
        if unresolved:
            return {"context": "GIF resend status: no unambiguous previously sent GIF is available in this turn's history. Ask which GIF the user means in their language. Do not call GIF tools or attach a new or previously inspected GIF for this resend."}

    def before_api(self, session_id="", turn_id="", **_):
        with self.lock:
            turn = self.turns.get(identity(session_id, turn_id))
            if turn:
                turn.final_digest = None

    def after_tool(self, tool_name="", args=None, result=None, status="", session_id="", turn_id="", **_):
        if tool_name not in DELIVERY_TOOLS:
            return
        key = identity(session_id, turn_id)
        if key is None:
            return
        selected = (candidate_from_result(tool_name, result)
                    if status == "ok" and isinstance(args, dict) and
                    args.get("attach_to_reply", True) is True else None)
        with self.lock:
            turn = self.turns.get(key)
            if not turn:
                return
            turn.final_digest = None
            if turn.resend_unresolved:
                return
            if turn.guard:
                turn.selection_count += 1
                if turn.selection_count > MAX_TURN_SELECTIONS:
                    turn.overflow = True
                    turn.eligible = False
                    return
            if selected is None:
                if isinstance(args, dict) and args.get("attach_to_reply") is False:
                    opted_out = candidate_from_result(tool_name, result) if status == "ok" else None
                    if opted_out:
                        key = fingerprint(opted_out[0])
                        if key is not None:
                            turn.denied.add(key)
                            turn.authorized.pop(key, None)
                # Do not resurrect an earlier selection after a failed or opted-out call.
                turn.eligible = False
                return
            if turn.candidate and turn.candidate != selected:
                turn.ambiguous = True
            turn.candidate = selected
            turn.eligible = True
            if turn.guard:
                key = fingerprint(selected[0])
                if key is not None:
                    turn.authorized.setdefault(key, set()).add(exact_fingerprint(selected[0]))

    def after_api(self, session_id="", turn_id="", finish_reason=None, assistant_message=None,
                  assistant_tool_call_count=None, **_):
        # Only the exact normal completed model text may be rewritten. Recovery
        # summaries, failed calls, tool rounds and interrupted turns do not qualify.
        final = None
        if finish_reason == "stop" and assistant_tool_call_count == 0:
            final = digest(getattr(assistant_message, "content", None))
        with self.lock:
            turn = self.turns.get(identity(session_id, turn_id))
            if turn:
                turn.final_digest = final

    def interim(self, session_id="", turn_id="", text="", **_):
        if not isinstance(text, str):
            return
        with self.lock:
            turn = self.turns.get(identity(session_id, turn_id))
            if turn and turn.candidate and (turn.candidate[0] in text or MEDIA.search(text)):
                turn.ambiguous = True

    def transform(self, response_text="", session_id="", turn_id="", platform="", **_):
        key = identity(session_id, turn_id)
        with self.lock:
            turn = self.turns.pop(key, None)
        if not turn or platform != "telegram" or monotonic() - turn.created > TTL:
            return None
        if not isinstance(response_text, str) or not response_text.strip():
            return None
        if turn.final_digest is None or digest(response_text) != turn.final_digest:
            return None
        text = response_text
        if turn.guard and self.guard_enabled():
            text, removed = strip_stale(text, turn.historical, turn.authorized, turn.denied, block_all=turn.overflow or turn.resend_unresolved)
            if removed:
                log.info("Suppressed stale, opted-out, or duplicate GIF attachment")
                # The native hook cannot return an empty replacement.
                if not text and not (turn.candidate and turn.eligible and not turn.ambiguous and not turn.overflow and not turn.resend_unresolved and self.enabled()):
                    text = "No new GIF was selected."
        if (turn.candidate and turn.eligible and not turn.ambiguous and not turn.overflow and not turn.resend_unresolved and self.enabled()):
            url, markdown = turn.candidate
            if url not in text and not MEDIA.search(text) and not SILENCE.fullmatch(text):
                log.info("Recovered omitted GIF attachment in final reply")
                text = (text.rstrip() + "\n\n" if text.strip() else "") + markdown
        return text if text != response_text else None

    def end(self, session_id="", turn_id="", **_):
        with self.lock:
            self.turns.pop(identity(session_id, turn_id), None)

    def finalize(self, session_id="", **_):
        if not session_id:
            return
        with self.lock:
            for key in list(self.turns):
                if key[0] == session_id:
                    self.turns.pop(key, None)

    def register(self):
        for name, handler in (
            ("pre_llm_call", self.begin),
            ("pre_api_request", self.before_api),
            ("post_api_request", self.after_api),
            ("api_request_error", self.before_api),
            ("post_tool_call", self.after_tool),
            ("on_interim_message", self.interim),
            ("transform_llm_output", self.transform),
            ("on_session_end", self.end),
            ("on_session_finalize", self.finalize),
        ):
            self.ctx.register_hook(name, handler)
