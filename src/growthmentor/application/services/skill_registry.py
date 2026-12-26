from __future__ import annotations

from growthmentor.domain.entities import SkillManifest


class SkillContractError(ValueError):
    pass


class SkillRegistryValidator:
    """Validates metadata only. It never imports or executes Skill code."""

    REQUIRED_PERMISSIONS = {"filesystem.read", "filesystem.write", "network", "model.local", "model.cloud"}

    def validate(self, manifest: SkillManifest) -> None:
        if not manifest.skill_id.strip():
            raise SkillContractError("skill_id is required.")
        if not manifest.version.strip():
            raise SkillContractError("version is required.")
        if not manifest.name_zh.strip():
            raise SkillContractError("Chinese Skill name is required.")
        if not manifest.input_schema or not manifest.output_schema:
            raise SkillContractError("Input and output schemas are required.")
        unknown = set(manifest.permissions) - self.REQUIRED_PERMISSIONS
        if unknown:
            raise SkillContractError(f"Unknown permissions: {sorted(unknown)}")
        if not manifest.quality_gates:
            raise SkillContractError("At least one quality gate is required.")
        if not manifest.evaluation_cases:
            raise SkillContractError("At least one evaluation case is required.")
        if manifest.release_state not in {"draft", "tested", "active", "deprecated"}:
            raise SkillContractError("Invalid release_state.")
