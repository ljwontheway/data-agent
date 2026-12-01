"""Skill registry: discovers, loads and manages Skill lifecycle."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

from loguru import logger

from app.skills.base import BaseSkill
from app.skills.manifest import SkillManifest, load_manifest

SKILLS_ROOT = Path(__file__).resolve().parent.parent.parent / "skills"


class _SkillEntry:
    """Internal bookkeeping for a registered skill."""

    def __init__(self, manifest: SkillManifest, handler_cls: type[BaseSkill] | None):
        self.manifest = manifest
        self.handler_cls = handler_cls
        self.enabled: bool = True


class SkillRegistry:
    """Central registry that discovers skills from the filesystem and
    synchronises their enabled/disabled state with the database."""

    def __init__(self):
        self._skills: dict[str, _SkillEntry] = {}

    # ---- Discovery ----

    def scan(self, root: Path | None = None) -> int:
        """Walk *root* (default ``data-agent-backend/skills/``) and register every valid
        skill package found.  Returns the number of skills loaded."""
        root = root or SKILLS_ROOT
        if not root.exists():
            logger.info(f"Skills root {root} does not exist – skipping scan")
            return 0

        count = 0
        for child in sorted(root.iterdir()):
            if not child.is_dir() or child.name.startswith(("_", ".")):
                continue
            manifest = load_manifest(child)
            if manifest is None:
                continue
            handler_cls = self._import_handler(child, manifest.name)
            self._skills[manifest.name] = _SkillEntry(manifest, handler_cls)
            count += 1
            logger.info(
                f"Registered skill: {manifest.name} v{manifest.version}"
                f" ({manifest.display_name})"
            )
        return count

    def _import_handler(
        self, skill_dir: Path, skill_name: str
    ) -> type[BaseSkill] | None:
        """Dynamically import ``handler.py`` from a skill directory and
        return the first :class:`BaseSkill` subclass found."""
        handler_path = skill_dir / "handler.py"
        if not handler_path.exists():
            logger.debug(f"No handler.py in {skill_dir}")
            return None

        module_name = f"skills.{skill_name}.handler"
        spec = importlib.util.spec_from_file_location(module_name, handler_path)
        if spec is None or spec.loader is None:
            return None

        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        except Exception as e:
            logger.warning(f"Failed to import handler for skill '{skill_name}': {e}")
            return None

        for attr_name in dir(module):
            attr = getattr(module, attr_name)
            if (
                isinstance(attr, type)
                and issubclass(attr, BaseSkill)
                and attr is not BaseSkill
            ):
                return attr
        return None

    # ---- DB sync ----

    def sync_with_db(self, db) -> None:
        """Synchronise enabled/disabled state from the ``skill_definitions``
        table.  Skills present on disk but absent in DB are inserted as
        enabled; DB rows without matching disk entry are left as-is.

        Also vectorizes skill intents into COLLECTION_SKILL_INTENTS for
        the vector pre-screening mechanism.
        """
        from app.metadata.models import SkillDefinition

        existing: dict[str, SkillDefinition] = {}
        for row in db.query(SkillDefinition).all():
            existing[row.name] = row

        for name, entry in self._skills.items():
            if name in existing:
                entry.enabled = existing[name].is_enabled
            else:
                new_row = SkillDefinition(
                    name=name,
                    display_name=entry.manifest.display_name,
                    description=entry.manifest.description,
                    category=entry.manifest.category,
                    version=entry.manifest.version,
                    is_enabled=True,
                )
                db.add(new_row)
                entry.enabled = True
        db.commit()

        self._sync_skill_intent_vectors()

    def _sync_skill_intent_vectors(self) -> None:
        """Vectorize enabled skill intents into COLLECTION_SKILL_INTENTS."""
        try:
            from app.metadata.vector_sync import sync_skill_intent
            for name, entry in self._skills.items():
                if not entry.enabled:
                    continue
                desc = entry.manifest.intent.description or entry.manifest.description
                examples = entry.manifest.intent.examples or []
                sync_skill_intent(name, desc, examples)
            logger.info(f"Vectorized intents for {sum(1 for e in self._skills.values() if e.enabled)} skill(s)")
        except Exception as e:
            logger.warning(f"Skill intent vectorization failed (non-fatal): {e}")

    # ---- Queries ----

    def get_active_skills(self) -> list[SkillManifest]:
        """Return manifests for all enabled skills."""
        return [
            e.manifest for e in self._skills.values() if e.enabled
        ]

    def get_all_skills(self) -> list[dict[str, Any]]:
        """Return a summary list of all registered skills (for API)."""
        return [
            {**e.manifest.to_dict(), "enabled": e.enabled}
            for e in self._skills.values()
        ]

    def get_skill_manifest(self, name: str) -> SkillManifest | None:
        entry = self._skills.get(name)
        return entry.manifest if entry else None

    def get_handler_class(self, name: str) -> type[BaseSkill] | None:
        entry = self._skills.get(name)
        return entry.handler_cls if entry else None

    def is_enabled(self, name: str) -> bool:
        entry = self._skills.get(name)
        return entry.enabled if entry else False

    def set_enabled(self, name: str, enabled: bool) -> bool:
        """Toggle a skill.  Returns False if skill not found."""
        entry = self._skills.get(name)
        if entry is None:
            return False
        entry.enabled = enabled
        return True

    def reload(self, root: Path | None = None) -> int:
        """Clear and re-scan skills from disk."""
        self._skills.clear()
        return self.scan(root)


# Module-level singleton
_registry: SkillRegistry | None = None


def get_skill_registry() -> SkillRegistry:
    """Return (and lazily initialise) the global SkillRegistry."""
    global _registry
    if _registry is None:
        _registry = SkillRegistry()
        count = _registry.scan()
        logger.info(f"SkillRegistry initialised with {count} skill(s)")
    return _registry
