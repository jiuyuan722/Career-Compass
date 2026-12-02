"""用户模块：维护个人资料、头像、账号及密码。
本模块拥有的 ORM 实体；表名、外键与版本字段须与 Alembic 迁移保持一致。"""
from sqlalchemy import JSON, Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, now


class User(Base):
    __tablename__ = 'users'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(256))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[str | None] = mapped_column(String(40), default=now, nullable=True)
    last_login_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    personal_info: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    avatar: Mapped[str | None] = mapped_column(String(200000), nullable=True)
