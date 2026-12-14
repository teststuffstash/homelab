"""Bounded, upstream-issued routing state; no caller chooses account identity (GW-RAIL-CODEX §Opaque turn state).

The state lives in the gateway's store (`codex_turn_states`, one row per session), read and written at
each request and answer — so turn 2 of a session carries turn 1's state whichever replica serves it
(Goal homelab#4465 pin 3). The bounds are unchanged: printable ASCII, MAX_STATE bytes of state, 128 for
the turn id, MAX_TURNS session rows (the least recently used evicted first)."""

from .store import Store

HEADER = "x-codex-turn-state"
MAX_STATE = 4096
MAX_TURNS = 1024


def bounded(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and all(32 <= ord(c) < 127 for c in value)


class TurnStates:
    def __init__(self, store: Store):
        self.store = store

    def request(self, session, account, doc, supplied):
        metadata = doc.get("client_metadata", {})
        turn = metadata.get("turn_id") if isinstance(metadata, dict) else None
        if not bounded(turn, 128):
            self.store.turn_state_drop(session)
            if supplied is not None:
                raise ValueError("turn-state-invalid")
            return None
        stored = self.store.turn_state_begin(session, account, turn, MAX_TURNS)
        if supplied is not None and (not bounded(supplied, MAX_STATE) or supplied != stored):
            raise ValueError("turn-state-invalid")
        return (account, turn)

    def response(self, session, key, value):
        if key is None or not bounded(value, MAX_STATE):
            return None
        return self.store.turn_state_install(session, key[0], key[1], value)
