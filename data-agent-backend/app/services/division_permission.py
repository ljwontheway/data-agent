"""Division permission service for role-based access control."""

from __future__ import annotations

import json
from typing import Any

from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.datart_mysql import get_datart_db_session
from app.models.datart_user import Role, RelRoleUser, PrivilegeSubjectResource, DimDivision


class DivisionPermissionService:
    """Service for division-level permission checking."""
    
    @staticmethod
    def is_super_admin(user_id: str) -> bool:
        """Check if user has ORG_OWNER role.
        
        Uses optimized JOIN query to check for ORG_OWNER role type.
        Returns False on database errors (fail-safe default).
        
        Args:
            user_id: The user's ID from the user table
            
        Returns:
            True if user has at least one ORG_OWNER role, False otherwise
        """
        if not user_id:
            return False
            
        try:
            with get_datart_db_session() as db:
                # Optimized query: JOIN rel_role_user and role tables
                query = (
                    select(Role.id)
                    .join(RelRoleUser, Role.id == RelRoleUser.role_id)
                    .where(RelRoleUser.user_id == user_id)
                    .where(Role.type == "ORG_OWNER")
                    .limit(1)
                )
                result = db.execute(query).first()
                is_admin = result is not None
                
                logger.debug(
                    f"Super admin check for user_id={user_id}: {is_admin}"
                )
                return is_admin
                
        except Exception as e:
            logger.error(
                f"Super admin check failed for user_id={user_id}: {e}",
                exc_info=True
            )
            # Fail-safe: default to regular user (most restrictive)
            return False

    @staticmethod
    def get_user_divisions(user_id: str) -> list[dict]:
        """Get divisions accessible to regular user.
        
        Query flow:
        1. Query privilege_subject_resource for division privilege records
        2. Parse metadata JSON array to extract division IDs
        3. Query dim_division table for matching divisions
        
        Args:
            user_id: The user's ID from the user table
            
        Returns:
            List of division dicts with id, name, alias_name fields.
            Returns empty list if no privileges found or on JSON parse errors.
        """
        if not user_id:
            logger.info(f"Empty user_id provided to get_user_divisions")
            return []
            
        try:
            with get_datart_db_session() as db:
                # Step 1: Query privilege records for DIVISION resource type
                privilege_query = (
                    select(PrivilegeSubjectResource.meta_data)
                    .where(PrivilegeSubjectResource.subject_id == user_id)
                    .where(PrivilegeSubjectResource.resource_type == "DIVISION")
                )
                privilege_results = db.execute(privilege_query).all()
                
                if not privilege_results:
                    logger.info(f"No division privileges found for user_id={user_id}")
                    return []
                
                # Step 2: Parse metadata JSON arrays and collect division IDs
                division_ids = set()
                for (metadata,) in privilege_results:
                    if not metadata:
                        continue
                    try:
                        ids = json.loads(metadata)
                        if isinstance(ids, list):
                            division_ids.update(str(id_val) for id_val in ids)
                    except json.JSONDecodeError as e:
                        logger.warning(
                            f"Invalid metadata JSON for user_id={user_id}: {e}, "
                            f"metadata={metadata}"
                        )
                        continue
                
                if not division_ids:
                    logger.info(f"No valid division IDs found for user_id={user_id}")
                    return []
                
                # Step 3: Query divisions by ID list
                division_query = (
                    select(DimDivision)
                    .where(DimDivision.id.in_(division_ids))
                    .order_by(DimDivision.id)
                )
                divisions = db.execute(division_query).scalars().all()
                
                # Convert to dict format
                result = [
                    {
                        "id": div.id,
                        "name": div.name,
                        "alias_name": div.alias_name
                    }
                    for div in divisions
                ]
                
                logger.info(
                    f"Found {len(result)} divisions for user_id={user_id}"
                )
                return result
                
        except Exception as e:
            logger.error(
                f"Failed to fetch divisions for user_id={user_id}: {e}",
                exc_info=True
            )
            # Re-raise to propagate to API layer for HTTP 500
            raise

    @staticmethod
    def get_all_divisions() -> list[dict]:
        """Get all divisions (for super admin).
        
        Returns all records from dim_division table ordered by id.
        
        Returns:
            List of all division dicts with id, name, alias_name fields.
            Returns empty list if no divisions exist.
        """
        try:
            with get_datart_db_session() as db:
                query = select(DimDivision).order_by(DimDivision.id)
                divisions = db.execute(query).scalars().all()
                
                result = [
                    {
                        "id": div.id,
                        "name": div.name,
                        "alias_name": div.alias_name
                    }
                    for div in divisions
                ]
                
                logger.debug(f"Retrieved {len(result)} total divisions")
                return result
                
        except Exception as e:
            logger.error(
                f"Failed to fetch all divisions: {e}",
                exc_info=True
            )
            # Re-raise to propagate to API layer for HTTP 500
            raise
