"""Unified Mentor execution entry.

Legacy is the default.
Graph execution requires explicit opt-in.
Never rerun the legacy executor after a graph failure.
"""

from app.agent.adaptive_mentor import MentorState, MentorTurn
from app.brain.runtime_graph import (
    build_runtime_graph,
    run_runtime_graph,
)


def execute_mentor_turn(
    mentor,
    state: MentorState,
    user_text: str,
    *,
    session_id: str | None = None,
    mode: str = "legacy",
) -> tuple[MentorState, MentorTurn]:

    if mode not in ("legacy", "graph"):
        raise ValueError("Unsupported execution mode")

    if not isinstance(state, MentorState):
        raise TypeError("Expected MentorState")

    if not isinstance(user_text, str) or not user_text.strip():
        raise ValueError("User message must not be empty")

    if mode == "graph" and not session_id:
        raise ValueError("Graph execution requires session_id")

    original = state.model_copy(deep=True)

    if mode == "legacy":
        new_state, turn = mentor.reply(
            state,
            user_text,
            session_id=session_id,
        )

    else:
        graph = build_runtime_graph(
            mentor.planner,
            mentor.registry,
            mentor.methods_catalog,
            response_validator=mentor.response_validator,
            experiment_designer=mentor.experiment_designer,
            max_steps=mentor.max_steps,
        )

        new_state, turn, _path = run_runtime_graph(
            graph,
            state,
            user_text,
            session_id=session_id,
        )

    # Fail closed on an invalid result.
    # Do not silently run another executor.
    if not isinstance(new_state, MentorState):
        raise TypeError("Executor returned invalid state")

    if not isinstance(turn, MentorTurn):
        raise TypeError("Executor returned invalid turn")

    if state != original:
        raise RuntimeError("Executor mutated caller state")

    if new_state.task != original.task:
        raise RuntimeError("Executor changed task identity")

    before = original.history
    after = new_state.history

    if len(after) != len(before) + 2:
        raise RuntimeError("Unexpected history length")

    if after[:len(before)] != before:
        raise RuntimeError("Existing history was modified")

    if (
        after[-2].role != "user"
        or after[-2].content != user_text.strip()
    ):
        raise RuntimeError("User history entry mismatch")

    if (
        after[-1].role != "assistant"
        or after[-1].content != turn.message
    ):
        raise RuntimeError("Assistant history entry mismatch")

    if (
        turn.experiment_protocol is not None
        and turn.action != "propose_experiment"
    ):
        raise RuntimeError(
            "Protocol supplied for non-experiment action"
        )

    return new_state, turn
