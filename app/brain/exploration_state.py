"""Deterministic Situation -> Action -> Outcome interview."""

from dataclasses import dataclass
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

# Reuse the existing domain model.
from app.memory.schema import ExperienceRecord


InterviewStage = Literal[
    "idle",
    "awaiting_situation",
    "awaiting_action",
    "awaiting_outcome",
]


class InterviewDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    situation: str | None = None
    action: str | None = None


class ExplorationInterview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: InterviewStage = "idle"

    draft: InterviewDraft = Field(
        default_factory=InterviewDraft
    )

    experiences: list[ExperienceRecord] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def check_stage(self):
        situation = self.draft.situation
        action = self.draft.action

        if self.stage in (
            "idle",
            "awaiting_situation",
        ):
            if situation is not None or action is not None:
                raise ValueError(
                    "No draft is allowed at this stage"
                )

        elif self.stage == "awaiting_action":
            if not situation or action is not None:
                raise ValueError(
                    "Action stage requires only situation"
                )

        elif self.stage == "awaiting_outcome":
            if not situation or not action:
                raise ValueError(
                    "Outcome stage requires situation and action"
                )

        return self


@dataclass(frozen=True)
class InterviewStepResult:
    interview: ExplorationInterview
    message: str
    completed: bool = False


def begin_interview(
    current: ExplorationInterview,
) -> InterviewStepResult:

    # Starting twice must not erase existing progress.
    if current.stage != "idle":
        return InterviewStepResult(
            current.model_copy(deep=True),
            "已有进行中的经历访谈，原有进度已保留。",
        )

    data = current.model_dump(mode="python")
    data["stage"] = "awaiting_situation"

    return InterviewStepResult(
        ExplorationInterview.model_validate(data),
        "请回想一次真实经历。当时发生了什么？",
    )


def submit_interview_answer(
    current: ExplorationInterview,
    answer: str,
) -> InterviewStepResult:

    if current.stage == "idle":
        raise ValueError("No active interview")

    if not isinstance(answer, str):
        raise TypeError("Answer must be text")

    answer = answer.strip()

    # Preserve the old interview's minimum-detail rule.
    if len(answer) < 8:
        return InterviewStepResult(
            current.model_copy(deep=True),
            "请补充更具体的事实、行动或结果。",
        )

    data = current.model_dump(mode="python")

    if current.stage == "awaiting_situation":
        data["draft"]["situation"] = answer
        data["stage"] = "awaiting_action"

        message = (
            "已记录情境。"
            "你本人具体采取了哪些行动？"
        )
        completed = False

    elif current.stage == "awaiting_action":
        data["draft"]["action"] = answer
        data["stage"] = "awaiting_outcome"

        message = (
            "已记录行动。最终结果如何？"
            "有哪些能够观察的变化？"
        )
        completed = False

    elif current.stage == "awaiting_outcome":
        data["experiences"].append({
            "situation": current.draft.situation,
            "action": current.draft.action,
            "outcome": answer,
        })

        data["draft"] = {
            "situation": None,
            "action": None,
        }
        data["stage"] = "idle"

        message = (
            "已记录完整经历。"
            "仅凭一次经历不能确定稳定的个人优势。"
        )
        completed = True

    else:
        raise ValueError("Invalid interview stage")

    return InterviewStepResult(
        ExplorationInterview.model_validate(data),
        message,
        completed,
    )


def cancel_interview(
    current: ExplorationInterview,
) -> InterviewStepResult:

    data = current.model_dump(mode="python")

    data["stage"] = "idle"
    data["draft"] = {
        "situation": None,
        "action": None,
    }

    return InterviewStepResult(
        ExplorationInterview.model_validate(data),
        "已取消未完成的访谈，已完成经历仍然保留。",
    )
