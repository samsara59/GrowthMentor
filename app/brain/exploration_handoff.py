"""Exploration question review for the unified brain."""

from uuid import uuid4

from app.brain.messages import AgentMessage


def normalize_question(text: str) -> str:
    """Normalize whitespace and letter case for exact repeats."""
    return "".join(text.split()).casefold()


def review_exploration_question(
    *,
    decision,
    history,
    session_id: str,
) -> dict:
    """
    Review one Supervisor-approved question.

    Does not run a second planner.
    Does not modify user memory.
    Does not claim to assess strengths.
    """

    if decision.action != "ask_user":
        raise ValueError(
            "Exploration requires an ask_user decision"
        )

    question = decision.message.strip()

    if not question:
        raise ValueError("Exploration question is empty")

    request_id = uuid4().hex

    task = AgentMessage(
        session_id=session_id,
        request_id=request_id,
        sender="supervisor",
        recipient="exploration",
        message_type="task_request",
        payload={
            "question": question,
            "focus": decision.focus,
        },
    )

    # The planner already sees the recent history.
    # The worker independently checks exact repetition.
    recent = [
        entry.content
        for entry in history
        if entry.role == "assistant"
    ][-5:]

    target = normalize_question(question)

    duplicate = any(
        normalize_question(previous) == target
        for previous in recent
    )

    status = (
        "duplicate"
        if duplicate
        else "approved"
    )

    result = AgentMessage(
        session_id=task.session_id,
        request_id=task.request_id,
        sender="exploration",
        recipient="supervisor",
        message_type="review_result",
        parent_id=task.message_id,
        payload={
            "status": status,
            "question": question,
            "focus": decision.focus,
        },
    )

    # Check message correlation before accepting result.
    if (
        result.parent_id != task.message_id
        or result.session_id != task.session_id
        or result.request_id != task.request_id
        or result.sender != "exploration"
        or result.recipient != "supervisor"
    ):
        raise ValueError(
            "Invalid Exploration Handoff correlation"
        )

    return {
        "status": status,
        "question": question,
        "focus": decision.focus,
        "request_id": result.request_id,
    }
