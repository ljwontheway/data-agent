"""Permission management: row/column-level access control."""

from __future__ import annotations

from typing import Optional
from loguru import logger

from app.services.division_permission import DivisionPermissionService


class PermissionContext:
    """Holds the current user's data access permissions."""

    def __init__(
        self,
        user_id: str = "",
        roles: list[str] | None = None,
        allowed_tables: list[str] | None = None,
        denied_columns: list[str] | None = None,
        row_filters: dict[str, str] | None = None,
        allowed_divisions: list[dict] | None = None,
        is_super_admin: bool = False,
    ):
        self.user_id = user_id
        self.roles = roles or []
        self.allowed_tables = allowed_tables  # None = all allowed
        self.denied_columns = denied_columns or []
        self.row_filters = row_filters or {}  # table_name -> WHERE clause
        self.allowed_divisions = allowed_divisions  # None = all allowed (super admin)
        self.is_super_admin = is_super_admin  # Cached super admin status

    def can_access_table(self, table_name: str) -> bool:
        if self.allowed_tables is None:
            return True
        return table_name in self.allowed_tables

    def get_row_filter(self, table_name: str) -> Optional[str]:
        return self.row_filters.get(table_name)

    def get_sensitive_columns(self) -> list[str]:
        return self.denied_columns

    def get_allowed_divisions(self) -> list[dict] | None:
        """Get user's allowed divisions.
        
        Returns:
            None if super admin (unrestricted access)
            List of division dicts if regular user
            Empty list if no divisions granted
        """
        return self.allowed_divisions


def get_permission_context(user_info: dict) -> PermissionContext:
    """Build permission context from user info.
    
    Enhanced to include division permissions based on database role checks.
    """
    user_id = user_info.get("user_id", "")
    roles = user_info.get("roles", [])
    
    # Check super admin status via database query
    is_super_admin = DivisionPermissionService.is_super_admin(user_id)
    
    if is_super_admin:
        return PermissionContext(
            user_id=user_id,
            roles=roles,
            is_super_admin=True,
            allowed_divisions=None,  # Unrestricted access
        )
    
    # Regular user: fetch divisions from privilege mappings
    try:
        divisions = DivisionPermissionService.get_user_divisions(user_id)
    except Exception as e:
        logger.error(
            f"Failed to fetch divisions for user_id={user_id} in permission context: {e}"
        )
        divisions = []  # Fail-safe: no divisions on error
    
    return PermissionContext(
        user_id=user_id,
        roles=roles,
        is_super_admin=False,
        allowed_divisions=divisions,
        denied_columns=[],
        row_filters={},
    )
