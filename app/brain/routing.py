"""Deterministic routing policy for the GrowthMentor brain."""

from typing import Literal


BrainBranch = Literal[
    "exploration",
    "knowledge",
    "action",
    "executive",
]


ACTION_BRANCH: dict[str, BrainBranch] = {
    "ask_user": "exploration",
    "retrieve_knowledge": "knowledge",
    "propose_experiment": "action",
    "respond": "executive",
}


def branch_for_action(action: str) -> BrainBranch:
    try:
        return ACTION_BRANCH[action]
    except KeyError as exc:
        raise ValueError(
            "Unsupported brain action"
        ) from exc
