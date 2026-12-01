"""用户全局配置服务：Redis 缓存 + Datart 数据库。"""

import json
from loguru import logger
from sqlalchemy import bindparam, text
from app.db.redis import get_redis_client
from app.db.datart_mysql import get_datart_db_session
from app.models.datart_user import (
    User,
    PrivilegeSubjectResource,
    DimDivision,
    DimAdChannelGroup,
    Role,
    RelRoleUser,
)

USER_CONFIG_KEY_PREFIX = "user:config:"
USER_CONFIG_TTL = 86400  # 24 小时


def get_user_config(user_id: str) -> dict:
    """获取用户配置，优先 Redis，miss 则从 Datart 数据库获取并缓存。
    
    Args:
        user_id: 用户名（username）
        
    Returns:
        用户配置字典，包含 user, divisions, games, channel_groups 四部分
    """
    if not user_id:
        logger.warning("get_user_config: user_id is empty, returning empty config")
        return _empty_config()

    redis = get_redis_client()
    key = f"{USER_CONFIG_KEY_PREFIX}{user_id}"

    # 1. Try Redis cache
    try:
        cached = redis.get(key)
        if cached:
            config = json.loads(cached)
            if (
                "game_scope" not in config
                or "division_scope" not in config
                or "channel_group_scope" not in config
            ):
                logger.info(f"get_user_config: legacy cache missing scope fields for user_id={user_id}, refreshing")
                try:
                    redis.delete(key)
                except Exception:
                    pass
            else:
                logger.info(
                    f"get_user_config: loaded from Redis cache for user_id={user_id}, "
                    f"is_super_admin={config.get('is_super_admin', False)}, "
                    f"game_scope={config.get('game_scope', 'restricted')}, "
                    f"divisions={len(config.get('divisions', []))}, "
                    f"games={len(config.get('games', []))}, "
                    f"channel_groups={len(config.get('channel_groups', []))}"
                )
                return config
    except Exception as e:
        logger.warning(f"Redis get user_config failed (fallback to database): {e}")

    # 2. Fetch from Datart database
    config = _fetch_from_datart_db(user_id)
    logger.info(
        f"get_user_config: fetched from Datart DB for user_id={user_id}, "
        f"user_found={bool(config.get('user'))}, "
        f"is_super_admin={config.get('is_super_admin', False)}, "
        f"game_scope={config.get('game_scope', 'restricted')}, "
        f"divisions={len(config.get('divisions', []))}, "
        f"games={len(config.get('games', []))}, "
        f"channel_groups={len(config.get('channel_groups', []))}"
    )

    # 3. Cache to Redis (even if user not found, cache empty config to avoid repeated DB queries)
    try:
        redis.set(key, json.dumps(config, ensure_ascii=False), ex=USER_CONFIG_TTL)
        logger.debug(f"get_user_config: cached to Redis for user_id={user_id}, TTL={USER_CONFIG_TTL}s")
    except Exception as e:
        logger.warning(f"Redis set user_config failed (cache miss, continuing): {e}")

    return config


def _fetch_from_datart_db(user_id: str) -> dict:
    """从 Datart 数据库查询用户信息和权限配置。
    
    Args:
        user_id: 用户名（username）
        
    Returns:
        用户配置字典
    """
    try:
        with get_datart_db_session() as db:
            # 1. 查询用户基本信息（通过 username 查询）
            user = db.query(User).filter(User.username == user_id).first()
            
            if not user:
                logger.warning(f"User not found in Datart DB: username={user_id}")
                return _empty_config()
            
            if not user.active:
                logger.warning(f"User is inactive in Datart DB: username={user_id}, id={user.id}")
                return _empty_config()
            
            # 2. 构建用户基本信息
            user_info = {
                "id": user.id,
                "email": user.email,
                "username": user.username,
                "name": user.name or user.username,
                "active": bool(user.active),
            }
            
            logger.info(
                f"_fetch_from_datart_db: found user in DB: username={user.username}, "
                f"id={user.id}, name={user.name}, active={user.active}"
            )

            is_super_admin = _is_super_admin(db, user.id)

            if is_super_admin:
                divisions = _fetch_all_divisions(db)
                channel_groups = _fetch_all_channel_groups(db)
                logger.info(
                    f"_fetch_from_datart_db: super admin user_id={user.id}, "
                    f"divisions={len(divisions)}, "
                    f"channel_groups={len(channel_groups)}, games omitted from cache"
                )
                return {
                    "user": user_info,
                    "is_super_admin": True,
                    "division_scope": "all",
                    "game_scope": "all",
                    "channel_group_scope": "all",
                    "divisions": divisions,
                    "games": [],
                    "channel_groups": channel_groups,
                }
            
            # 3. 查询用户的事业部权限（真实数据）
            divisions = _fetch_user_divisions(db, user.id)
            
            # 4. 查询用户的游戏权限（真实数据）
            games = _fetch_user_games(user.id)

            # 5. 查询用户的渠道组权限（真实数据）
            channel_groups = _fetch_user_channel_groups(db, user.id)
            
            return {
                "user": user_info,
                "is_super_admin": False,
                "division_scope": "restricted",
                "game_scope": "restricted",
                "channel_group_scope": "restricted",
                "divisions": divisions,
                "games": games,
                "channel_groups": channel_groups,
            }
    
    except Exception as e:
        logger.error(f"Failed to fetch user config from Datart DB: {e}", exc_info=True)
        return _empty_config()


def _is_super_admin(db, user_id: str) -> bool:
    """Check whether the Datart user has ORG_OWNER role."""
    if not user_id:
        return False

    try:
        role = (
            db.query(Role.id)
            .join(RelRoleUser, Role.id == RelRoleUser.role_id)
            .filter(RelRoleUser.user_id == user_id)
            .filter(Role.type == "ORG_OWNER")
            .first()
        )
        return role is not None
    except Exception as e:
        logger.error(f"Failed to check super admin for user_id={user_id}: {e}", exc_info=True)
        return False


def _fetch_all_divisions(db) -> list[dict]:
    """Fetch all divisions for super admin users."""
    try:
        divisions_data = db.query(DimDivision).order_by(DimDivision.id).all()
        return [
            {
                "id": div.id,
                "name": div.name or div.alias_name or div.id,
            }
            for div in divisions_data
        ]
    except Exception as e:
        logger.error(f"Failed to fetch all divisions: {e}", exc_info=True)
        return []


def _normalize_privilege_ids(meta_data: str | list | None) -> list[str]:
    """将权限 metadata 统一解析为字符串 ID 列表。"""
    if not meta_data:
        return []

    try:
        raw_items = json.loads(meta_data) if isinstance(meta_data, str) else meta_data
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse privilege metadata JSON: {e}, meta_data={meta_data}")
        return []

    if not isinstance(raw_items, list):
        logger.warning(
            f"Invalid privilege metadata format: expected list, got {type(raw_items).__name__}"
        )
        return []

    normalized_ids: list[str] = []
    for item in raw_items:
        value = str(item).strip()
        if not value:
            continue
        if "#" in value:
            value = value.split("#")[-1].strip()
        normalized_ids.append(value)
    return normalized_ids


def _parse_channel_group_privilege_values(meta_data: str | list | None) -> list[dict]:
    """解析 CHANNEL_GROUP 四层 metadata 为组合 ID。"""
    if not meta_data:
        return []

    try:
        raw_items = json.loads(meta_data) if isinstance(meta_data, str) else meta_data
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse channel group privilege metadata JSON: {e}, meta_data={meta_data}")
        return []

    if not isinstance(raw_items, list):
        logger.warning(
            f"Invalid channel group metadata format: expected list, got {type(raw_items).__name__}"
        )
        return []

    parsed_items: list[dict] = []
    for item in raw_items:
        value = str(item).strip()
        if not value:
            continue
        parts = value.split("#")
        if len(parts) < 4:
            logger.warning(f"Unexpected channel group privilege item format: {value}")
            continue
        division = parts[0].strip()
        if division.startswith("D-"):
            division = division[2:]
        elif division.startswith("D"):
            division = division[1:]
        raw_id = parts[3].strip()
        if not division or not raw_id:
            continue
        parsed_items.append(
            {
                "id": f"{division}_{raw_id}",
                "raw_id": raw_id,
                "division_id": division,
            }
        )
    return parsed_items


def _fetch_all_channel_groups(db) -> list[dict]:
    """Fetch all channel groups for super admin users."""
    try:
        groups_data = db.query(DimAdChannelGroup).order_by(
            DimAdChannelGroup.division, DimAdChannelGroup.id
        ).all()
        return [
            {
                "id": f"{str(group.division or '').strip()}_{str(group.id or '').strip()}",
                "raw_id": str(group.id or "").strip(),
                "name": group.name or group.id,
                "division_id": str(group.division or "").strip(),
                "ad_putin": str(group.ad_putin or "").strip(),
            }
            for group in groups_data
            if str(group.division or "").strip() and str(group.id or "").strip()
        ]
    except Exception as e:
        logger.error(f"Failed to fetch all channel groups: {e}", exc_info=True)
        return []


def _fetch_user_divisions(db, user_id: str) -> list[dict]:
    """查询用户的事业部权限。
    
    流程：
    1. 从 privilege_subject_resource 表查询用户权限记录
    2. 解析 metadata 字段获取事业部 ID 列表
    3. 从 dim_division 表查询事业部详情
    
    Args:
        db: 数据库 session
        user_id: 用户 ID（user.id，不是 username）
        
    Returns:
        事业部列表: [{"id": "11", "name": "XX事业部"}, ...]
    """
    try:
        # 1. 查询用户的事业部权限记录
        privilege = db.query(PrivilegeSubjectResource).filter(
            PrivilegeSubjectResource.subject_id == user_id,
            PrivilegeSubjectResource.resource_type == 'DIVISION'
        ).first()
        
        if not privilege:
            logger.info(f"No privilege record found for user_id={user_id}, resource_type=DIVISION")
            return []
        
        if not privilege.meta_data:
            logger.info(f"Privilege record exists but meta_data is empty for user_id={user_id}")
            return []
        
        # 2. 解析 metadata JSON 数组
        division_ids = _normalize_privilege_ids(privilege.meta_data)
        
        if not division_ids:
            logger.info(f"Empty division list in metadata for user_id={user_id}")
            return []
        
        logger.info(f"User {user_id} has {len(division_ids)} division IDs: {division_ids}")
        
        # 3. 查询事业部详情
        divisions_data = db.query(DimDivision).filter(
            DimDivision.id.in_(division_ids)
        ).all()
        
        if not divisions_data:
            logger.warning(
                f"No divisions found in dim_division for user_id={user_id}, "
                f"division_ids={division_ids}"
            )
            return []
        
        # 4. 构建返回结果（按假数据格式：{"id": "11", "name": "XX事业部"}）
        divisions = []
        for div in divisions_data:
            division_dict = {
                "id": div.id,
                "name": div.name or div.alias_name or div.id,  # name 优先，fallback 到 alias_name 或 id
            }
            divisions.append(division_dict)
        
        logger.info(
            f"Fetched {len(divisions)} divisions for user_id={user_id}: "
            f"{[d['id'] for d in divisions]}"
        )
        
        return divisions
    
    except Exception as e:
        logger.error(f"Failed to fetch divisions for user_id={user_id}: {e}", exc_info=True)
        return []


def _fetch_user_channel_groups(db, user_id: str) -> list[dict]:
    """查询用户的渠道组权限。"""
    try:
        privilege = db.query(PrivilegeSubjectResource).filter(
            PrivilegeSubjectResource.subject_id == user_id,
            PrivilegeSubjectResource.resource_type == "CHANNEL_GROUP",
        ).first()

        if not privilege:
            logger.info(
                f"No privilege record found for user_id={user_id}, resource_type=CHANNEL_GROUP"
            )
            return []

        parsed_items = _parse_channel_group_privilege_values(privilege.meta_data)
        if not parsed_items:
            logger.info(f"Empty channel group list in metadata for user_id={user_id}")
            return []

        authorized_composite_ids = [item["id"] for item in parsed_items]
        groups_data = search_channel_groups_by_ids(authorized_composite_ids)
        if not groups_data:
            logger.warning(
                f"No channel groups found in dim_ad_channel_group for user_id={user_id}, "
                f"channel_group_ids={authorized_composite_ids}"
            )
            return []

        channel_groups = groups_data
        logger.info(
            f"Fetched {len(channel_groups)} channel groups for user_id={user_id}: "
            f"{[g['id'] for g in channel_groups]}"
        )
        return channel_groups
    except Exception as e:
        logger.error(f"Failed to fetch channel groups for user_id={user_id}: {e}", exc_info=True)
        return []


def _fetch_user_games(user_id: str) -> list[dict]:
    """获取数据游戏权限（阶段 3）。
    
    Args:
        user_id: 用户 ID
        
    Returns:
        游戏列表： [{"gameId": "5179", "gameName": "传奇霸主", "division": "11"}]
    """
    logger.debug(f"_fetch_user_games: Fetched games data for user_id={user_id}")
    game_ids = get_user_games(user_id)
    games = search_games_by_ids(game_ids)

    # games = [
    #     {"gameId": "5179", "gameName": "传奇霸主", "division": "11"},
    #     {"gameId": "6293", "gameName": "白蛇传奇", "division": "11"},
    #     {"gameId": "7530", "gameName": "帝王霸业", "division": "11"},
    # ]
    
    return games


def search_games_by_name(game_name: str, division_ids: list[str]) -> list[dict]:
    """模糊查询游戏。

    Args:
        game_name: 游戏名称关键词
        division_ids: 多个事业部ID字符串

    Returns:
        父游戏列表: [{"gameId": "14_5179", "gameName": "传奇霸主", "division": "11"}, ...]
    """

    normalized_ids = [str(did).strip() for did in division_ids if str(did).strip()]
    if not normalized_ids:
        return []
    try:
        logger.info(f"Searching for games with division_ids={division_ids}")
        with get_datart_db_session() as db:
            sql = text(
                f"SELECT division, CONCAT(division, '_', value) AS gameId, "
                "original_name AS gameName FROM group_game "
                "WHERE parent IS NOT NULL AND parent != '' "
                "AND original_name LIKE :pattern "
                "AND division IN :division_ids "
                "AND parent IN ("
                "  SELECT value FROM group_game WHERE parent IS NULL OR parent = ''"
                ")"
            )
            rows = db.execute(sql, {"pattern": f"%{game_name}%", "division_ids": normalized_ids}).fetchall()
            return [
                {"division": row.division, "gameId": row.gameId, "gameName": row.gameName}
                for row in rows
            ]
    except Exception as e:
        logger.error(f"按名称搜索游戏失败 '{game_name}': {e}", exc_info=True)
        return []


def search_games_by_ids(game_ids: list[str]) -> list[dict]:
    """根据完整 gameId 查询游戏。

    Args:
        game_ids: 完整游戏 ID 列表，如 ["14_5179"]

    Returns:
        游戏列表: [{"gameId": "14_5179", "gameName": "传奇霸主", "division": "14"}, ...]
    """
    normalized_ids = [str(gid).strip() for gid in game_ids if str(gid).strip()]
    if not normalized_ids:
        return []

    try:
        with get_datart_db_session() as db:
            sql = text(
                "SELECT division, CONCAT(division, '_', value) AS gameId, "
                "original_name AS gameName FROM group_game "
                "WHERE CONCAT(division, '_', value) IN :game_ids"
            ).bindparams(bindparam("game_ids", expanding=True))
            rows = db.execute(sql, {"game_ids": normalized_ids}).fetchall()
            return [
                {"division": row.division, "gameId": row.gameId, "gameName": row.gameName}
                for row in rows
            ]
    except Exception as e:
        logger.error(f"Failed to search games by ids {normalized_ids}: {e}", exc_info=True)
        return []


def search_child_games_by_parent_ids(parent_game_ids: list[str]) -> list[dict]:
    """根据父游戏 ID 查询其下属子游戏。

    Args:
        parent_game_ids: 父游戏 ID 列表，如 ["11_7531"]

    Returns:
        子游戏列表:
        [
            {
                "division": "11",
                "gameId": "11_7532",
                "gameName": "子游戏A",
                "parentGameId": "11_7531",
            }
        ]
    """
    normalized_ids = [str(gid).strip() for gid in parent_game_ids if str(gid).strip()]
    if not normalized_ids:
        return []

    try:
        with get_datart_db_session() as db:
            sql = text(
                "SELECT division, CONCAT(division, '_', value) AS gameId, "
                "original_name AS gameName, CONCAT(division, '_', parent) AS parentGameId "
                "FROM group_game "
                "WHERE CONCAT(division, '_', parent) IN :parent_game_ids"
            ).bindparams(bindparam("parent_game_ids", expanding=True))
            rows = db.execute(sql, {"parent_game_ids": normalized_ids}).fetchall()
            return [
                {
                    "division": row.division,
                    "gameId": row.gameId,
                    "gameName": row.gameName,
                    "parentGameId": row.parentGameId,
                }
                for row in rows
            ]
    except Exception as e:
        logger.error(
            f"Failed to search child games by parent ids {normalized_ids}: {e}",
            exc_info=True,
        )
        return []


def search_channel_groups_by_name(channel_group_name: str,division_ids: list[str] | None = None) -> list[dict]:
    """按名称模糊查询渠道组。"""
    normalized_name = str(channel_group_name or "").strip()
    normalized_division_ids = [
        str(division_id).strip()
        for division_id in (division_ids or [])
        if str(division_id).strip()
    ]
    if not normalized_name:
        return []

    try:
        with get_datart_db_session() as db:
            sql = (
                text(
                    "SELECT CONCAT(division, '_', id) AS id, id AS raw_id, name, ad_putin, division "
                    "FROM dim_ad_channel_group "
                    "WHERE name LIKE :pattern"
                )
                if not normalized_division_ids
                else text(
                    "SELECT CONCAT(division, '_', id) AS id, id AS raw_id, name, ad_putin, division "
                    "FROM dim_ad_channel_group "
                    "WHERE name LIKE :pattern AND division IN :division_ids"
                ).bindparams(bindparam("division_ids", expanding=True))
            )
            params = {"pattern": f"%{normalized_name}%"}
            if normalized_division_ids:
                params["division_ids"] = normalized_division_ids
            rows = db.execute(sql, params).fetchall()
            return [
                {
                    "id": str(row.id),
                    "raw_id": str(row.raw_id or "").strip(),
                    "name": row.name or str(row.id),
                    "division_id": str(row.division or "").strip(),
                    "ad_putin": str(row.ad_putin or "").strip(),
                }
                for row in rows
            ]
    except Exception as e:
        logger.error(f"Failed to search channel groups by name '{normalized_name}': {e}", exc_info=True)
        return []


def search_channel_groups_by_ids(channel_group_ids: list[str]) -> list[dict]:
    """按 ID 查询渠道组。"""
    normalized_ids = [str(group_id).strip() for group_id in channel_group_ids if str(group_id).strip()]
    if not normalized_ids:
        return []

    try:
        with get_datart_db_session() as db:
            sql = text(
                "SELECT CONCAT(division, '_', id) AS id, id AS raw_id, name, ad_putin, division "
                "FROM dim_ad_channel_group WHERE CONCAT(division, '_', id) IN :channel_group_ids"
            ).bindparams(bindparam("channel_group_ids", expanding=True))
            rows = db.execute(sql, {"channel_group_ids": normalized_ids}).fetchall()
            return [
                {
                    "id": str(row.id),
                    "raw_id": str(row.raw_id or "").strip(),
                    "name": row.name or str(row.id),
                    "division_id": str(row.division or "").strip(),
                    "ad_putin": str(row.ad_putin or "").strip(),
                }
                for row in rows
            ]
    except Exception as e:
        logger.error(f"Failed to search channel groups by ids {normalized_ids}: {e}", exc_info=True)
        return []


def _empty_config() -> dict:
    """返回空配置。"""
    return {
        "user": {},
        "is_super_admin": False,
        "division_scope": "restricted",
        "game_scope": "restricted",
        "channel_group_scope": "restricted",
        "divisions": [],
        "games": [],
        "channel_groups": [],
    }


def get_user_games(user_id: str) -> list[str]:
    """查询用户有权限的游戏 ID 列表。

    从 privilege_subject_resource 表读取 GAME 类型权限，
    读取metadata中的數据格式如下["D-14#安卓#52402#53049","D-14#安卓#53201#53202"]
    将 metadata 中的字符串按 '#' 拆分，第一层为事业部，第二为顶级分类，第三层为父游戏ID，第四层为子游戏ID；
    game_ids集合来源，取第一层（去掉 'D-'）和第三层组合为父游戏 ID后的组合

    Args:
        user_id: 用户 ID（subject_id）

    Returns:
        游戏 ID 列表，如 ["14_53049", "14_53202"]
    """
    try:
        with get_datart_db_session() as db:
            sql = text(
                "SELECT metadata FROM privilege_subject_resource "
                "WHERE subject_id = :subject_id AND resource_type = 'GAME'"
            )
            rows = db.execute(sql, {"subject_id": user_id}).fetchall()
            game_ids = []
            for row in rows:
                metadata = row.metadata
                if not metadata:
                    continue
                try:
                    items = json.loads(metadata) if isinstance(metadata, str) else metadata
                    if not isinstance(items, list):
                        continue
                    for item in items:
                        parts = item.split("#")
                        if len(parts) >= 4:
                            division = parts[0]
                            if division.startswith("D-"):
                                division = division[2:]
                            elif division.startswith("D"):
                                division = division[1:]
                            pgame = parts[2]
                            game = parts[3]
                            game_ids.append(f"{division}_{pgame}")
                except (json.JSONDecodeError, TypeError) as e:
                    logger.warning(f"Failed to parse game metadata for user_id={user_id}: {e}")
            return game_ids
    except Exception as e:
        logger.error(f"Failed to fetch user games for user_id={user_id}: {e}", exc_info=True)
        return []


def invalidate_user_config(user_id: str) -> None:
    """清除指定用户的配置缓存（用于权限变更后刷新）。
    
    Args:
        user_id: 用户名（username）
    """
    redis = get_redis_client()
    key = f"{USER_CONFIG_KEY_PREFIX}{user_id}"
    try:
        redis.delete(key)
        logger.info(f"Invalidated user config cache for user_id={user_id}")
    except Exception as e:
        logger.warning(f"Redis invalidate user_config failed: {e}")
