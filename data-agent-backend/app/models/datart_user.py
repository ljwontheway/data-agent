"""Datart user database models."""

from sqlalchemy import Column, String, Boolean, TIMESTAMP, Text

from app.db.datart_mysql import DatartBase


class User(DatartBase):
    """Datart user table model."""
    
    __tablename__ = "user"
    
    id = Column(String(32), primary_key=True)
    email = Column(String(255), nullable=False, unique=True)
    username = Column(String(255), nullable=False, unique=True)
    password = Column(String(255), nullable=False)
    active = Column(Boolean, default=True)
    name = Column(String(255))
    description = Column(String(255))
    avatar = Column(String(255))
    create_time = Column(TIMESTAMP)
    create_by = Column(String(32))
    update_time = Column(TIMESTAMP)
    update_by = Column(String(32))


class PrivilegeSubjectResource(DatartBase):
    """用户权限资源关联表。"""
    
    __tablename__ = "privilege_subject_resource"
    
    id = Column(String(32), primary_key=True)
    org_id = Column(String(32))
    subject_id = Column(String(32), nullable=False)
    subject_type = Column(String(32), nullable=False)
    resource_type = Column(String(64), nullable=False)
    meta_data = Column("metadata", Text)  # JSON 数组字符串，如 ["11","14","29","8"]
    create_time = Column(TIMESTAMP)
    create_by = Column(String(32), nullable=False)
    update_time = Column(TIMESTAMP)
    update_by = Column(String(32))


class DimDivision(DatartBase):
    """事业部维度表。"""
    
    __tablename__ = "dim_division"
    
    id = Column(String(12), primary_key=True)
    name = Column(String(64))
    alias_name = Column(String(128))


class DimAdChannelGroup(DatartBase):
    """广告渠道组维度表。"""

    __tablename__ = "dim_ad_channel_group"

    id = Column(String(64), primary_key=True)
    name = Column(String(255))
    ad_putin = Column(String(64))
    division = Column(String(12))


class Role(DatartBase):
    """Datart role table model."""
    
    __tablename__ = "role"
    
    id = Column(String(32), primary_key=True)
    name = Column(String(255), nullable=False)
    type = Column(String(32))  # 'ORG_OWNER' for super admin
    org_id = Column(String(32))
    create_time = Column(TIMESTAMP)
    create_by = Column(String(32))
    update_time = Column(TIMESTAMP)
    update_by = Column(String(32))


class RelRoleUser(DatartBase):
    """User-role relationship table."""
    
    __tablename__ = "rel_role_user"
    
    id = Column(String(32), primary_key=True)
    user_id = Column(String(32), nullable=False, index=True)
    role_id = Column(String(32), nullable=False, index=True)
    create_time = Column(TIMESTAMP)
    create_by = Column(String(32))
