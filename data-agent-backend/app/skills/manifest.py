"""Skill manifest parsing and data structures."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from loguru import logger


@dataclass
class SkillParameter:
    """A single parameter a Skill accepts."""

    name: str
    type: str = "string"
    required: bool = False
    description: str = ""
    default: Any = None
    options: list[str] = field(default_factory=list)


@dataclass
class SkillIntent:
    """Intent routing metadata declared by a Skill."""

    keywords: list[str] = field(default_factory=list)
    description: str = ""
    examples: list[str] = field(default_factory=list)


@dataclass
class SkillManifest:
    """Parsed representation of a Skill's manifest.yaml."""

    name: str
    display_name: str = ""
    version: str = "1.0.0"
    description: str = ""
    author: str = ""
    category: str = "custom"
    intent: SkillIntent = field(default_factory=SkillIntent)
    parameters: list[SkillParameter] = field(default_factory=list)
    data_sources: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    response_type: str = "text"
    skill_dir: Path | None = None

    @classmethod
    def from_yaml(cls, path: Path) -> "SkillManifest":
        """Load a manifest from a YAML file."""
        with open(path, "r", encoding="utf-8") as f:
            raw: dict = yaml.safe_load(f)

        if not raw or "name" not in raw:
            raise ValueError(f"Invalid manifest at {path}: missing 'name'")

        intent_raw = raw.get("intent", {})
        intent = SkillIntent(
            keywords=intent_raw.get("keywords", []),
            description=intent_raw.get("description", ""),
            examples=intent_raw.get("examples", []),
        )

        params = []
        for p in raw.get("parameters", []):
            params.append(SkillParameter(
                name=p["name"],
                type=p.get("type", "string"),
                required=p.get("required", False),
                description=p.get("description", ""),
                default=p.get("default"),
                options=p.get("options", []),
            ))

        return cls(
            name=raw["name"],
            display_name=raw.get("display_name", raw["name"]),
            version=raw.get("version", "1.0.0"),
            description=raw.get("description", ""),
            author=raw.get("author", ""),
            category=raw.get("category", "custom"),
            intent=intent,
            parameters=params,
            data_sources=raw.get("data_sources", []),
            permissions=raw.get("permissions", []),
            response_type=raw.get("response_type", "text"),
            skill_dir=path.parent,
        )

    def to_dict(self) -> dict:
        """Serialise for API responses."""
        return {
            "name": self.name,
            "display_name": self.display_name,
            "version": self.version,
            "description": self.description,
            "author": self.author,
            "category": self.category,
            "intent": {
                "keywords": self.intent.keywords,
                "description": self.intent.description,
                "examples": self.intent.examples,
            },
            "parameters": [
                {
                    "name": p.name,
                    "type": p.type,
                    "required": p.required,
                    "description": p.description,
                    "default": p.default,
                    "options": p.options,
                }
                for p in self.parameters
            ],
            "data_sources": self.data_sources,
            "permissions": self.permissions,
            "response_type": self.response_type,
        }


def load_manifest(skill_dir: Path) -> SkillManifest | None:
    """Attempt to load a manifest from a skill directory."""
    manifest_path = skill_dir / "manifest.yaml"
    if not manifest_path.exists():
        manifest_path = skill_dir / "manifest.yml"
    if not manifest_path.exists():
        logger.debug(f"No manifest found in {skill_dir}")
        return None
    try:
        return SkillManifest.from_yaml(manifest_path)
    except Exception as e:
        logger.warning(f"Failed to parse manifest in {skill_dir}: {e}")
        return None
