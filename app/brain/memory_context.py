"""Shared memory context for the GrowthMentor Brain."""

from pydantic import BaseModel, Field


class BrainMemoryContext(BaseModel):
    """Memory made available to the current brain turn."""

    confirmed_notes: list[dict] = Field(
        default_factory=list
    )
    practice_context: list[dict] = Field(
        default_factory=list
    )


class BrainMemoryAdapter:
    """Read existing stores without changing their schema."""

    def __init__(self, growth_store, practice_store):
        self.growth_store = growth_store
        self.practice_store = practice_store

    def load_context(
        self,
        session_id: str,
        allow_persistent_memory: bool,
    ) -> BrainMemoryContext:

        if not allow_persistent_memory:
            return BrainMemoryContext()

        notes = self.growth_store.list_notes(
            session_id,
            limit=50,
        )

        confirmed = [
            {
                "category": note["category"],
                "text": note["content"],
            }
            for note in notes[-5:]
        ]

        practice = self.practice_store.reflection_context(
            session_id,
            limit=6,
        )

        return BrainMemoryContext(
            confirmed_notes=confirmed,
            practice_context=practice,
        )

    @staticmethod
    def to_legacy_notes(
        context: BrainMemoryContext,
    ) -> list[dict]:
        """Compatibility with the existing MentorState."""
        return (
            context.confirmed_notes
            + context.practice_context
        )
