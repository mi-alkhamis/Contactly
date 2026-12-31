from datetime import UTC, datetime
from enum import IntEnum
from typing import ClassVar
from uuid import UUID, uuid4

from flask_login import UserMixin
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Unicode,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, relationship
from sqlalchemy.orm import mapped_column as col
from werkzeug.security import check_password_hash, generate_password_hash


def now():
    return datetime.now(UTC).replace(tzinfo=None)


class Role(IntEnum):
    EMPLOYEE = 1
    CONTACT_ADMIN = 2
    SUPER_ADMIN = 3


class ContactType(IntEnum):
    PERSON = 1
    SERVICE = 2


class Base(DeclarativeBase):
    pass


class Timestamps:
    created_at = col(DateTime, default=now, nullable=False)
    updated_at = col(DateTime, default=now, onupdate=now, nullable=False)


class User(UserMixin, Timestamps, Base):
    __tablename__ = "users"
    id = col(Uuid, primary_key=True, default=uuid4)
    username = col(Unicode(100), unique=True, nullable=False)
    display_name = col(Unicode(150), nullable=False)
    password_hash = col(String(255), nullable=False)
    role = col(SmallInteger, default=1, nullable=False)
    is_active = col(Boolean, default=True, nullable=False)
    last_login_at = col(DateTime)
    __table_args__ = (CheckConstraint("role IN (1,2,3)", name="valid_role"),)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password, method="scrypt")

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Audit(Timestamps):
    created_by = col(ForeignKey("users.id"), nullable=False)
    updated_by = col(ForeignKey("users.id"), nullable=False)

    def stamp(self, actor):
        if self.id is None:
            self.created_by = actor
        self.updated_by = actor
        self.updated_at = now()


class Unit(Audit, Base):
    __tablename__ = "organization_units"
    id = col(Uuid, primary_key=True, default=uuid4)
    name = col(Unicode(150), nullable=False)
    parent_id = col(ForeignKey("organization_units.id"), index=True)
    __table_args__ = (
        Index("uq_siblings", "parent_id", "name", unique=True),
        Index("uq_roots", "name", unique=True, sqlite_where=text("parent_id IS NULL")),
        CheckConstraint("parent_id <> id", name="not_self"),
        CheckConstraint("length(trim(name)) > 0", name="unit_name"),
    )


class Contact(Audit, Base):
    __tablename__ = "contacts"
    id = col(Uuid, primary_key=True, default=uuid4)
    contact_type = col(SmallInteger, nullable=False)
    organization_unit_id = col(ForeignKey("organization_units.id"), nullable=False)
    unit = relationship(Unit, lazy="joined")
    local_telephone = col(String(30), nullable=False)
    deleted_at = col(DateTime)
    deleted_by = col(ForeignKey("users.id"))
    __table_args__ = (
        CheckConstraint("contact_type IN (1,2)", name="valid_type"),
        CheckConstraint("length(trim(local_telephone)) > 0", name="valid_extension"),
        CheckConstraint(
            "(deleted_at IS NULL) = (deleted_by IS NULL)", name="deletion_pair"
        ),
        Index("unit_totals", "organization_unit_id", "deleted_at", "contact_type"),
    )
    __mapper_args__: ClassVar[dict] = {
        "polymorphic_on": contact_type,
        "polymorphic_abstract": True,
    }


DEFAULT_LEVEL_ID = UUID("3b7b3fa8489241c29667b646b6ab4fa7")


class JobLevel(Base):
    __tablename__ = "job_levels"
    id = col(Uuid, primary_key=True, default=uuid4)
    name = col(Unicode(100), nullable=False, unique=True)
    sort_order = col(Integer, nullable=False)
    __table_args__ = (
        CheckConstraint("trim(name) <> '' AND sort_order >= 0", name="valid_level"),
    )


class Person(Contact):
    __tablename__ = "people"
    contact_id = col(ForeignKey("contacts.id", ondelete="CASCADE"), primary_key=True)
    first_name = col(Unicode(100), nullable=False)
    last_name = col(Unicode(100), nullable=False)
    title = col(Unicode(150), nullable=True)
    level_id = col(
        ForeignKey("job_levels.id", name="fk_people_level"),
        nullable=False,
        index=True,
        default=DEFAULT_LEVEL_ID,
        server_default=DEFAULT_LEVEL_ID.hex,
    )
    level = relationship(JobLevel, lazy="joined")
    __table_args__ = (
        CheckConstraint(
            "trim(first_name) <> '' AND trim(last_name) <> '' AND trim(title) <> ''",
            name="person_fields",
        ),
    )
    __mapper_args__: ClassVar[dict] = {
        "polymorphic_identity": ContactType.PERSON,
        "polymorphic_load": "inline",
    }

    @property
    def display_name(self):
        return f"{self.first_name} {self.last_name}"


class Service(Contact):
    __tablename__ = "services"
    contact_id = col(ForeignKey("contacts.id", ondelete="CASCADE"), primary_key=True)
    title = col(Unicode(150), nullable=False)
    __table_args__ = (CheckConstraint("trim(title) <> ''", name="service_title"),)
    __mapper_args__: ClassVar[dict] = {
        "polymorphic_identity": ContactType.SERVICE,
        "polymorphic_load": "inline",
    }

    @property
    def display_name(self):
        return self.title


class Setting(Base):
    __tablename__ = "app_settings"
    key = col(String(100), primary_key=True)
    value = col(Unicode, nullable=False)
    updated_at = col(DateTime, default=now, onupdate=now, nullable=False)
    updated_by = col(ForeignKey("users.id"), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "(key='organization_view' AND value IN ('flat','hierarchical')) OR "
            "(key='password_min_length' AND CAST(value AS INTEGER) BETWEEN 5 AND 128 "
            "AND CAST(CAST(value AS INTEGER) AS TEXT)=value)",
            name="valid_setting",
        ),
    )
