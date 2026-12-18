from datetime import datetime

from sqlalchemy import (
    String, Integer, DateTime, ForeignKey, UniqueConstraint
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    drafts: Mapped[list["Draft"]] = relationship(back_populates="user")


class Hero(Base):
    __tablename__ = "heroes"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    localized_name: Mapped[str | None] = mapped_column(String(100))
    primary_attribute: Mapped[str | None] = mapped_column(String(20))
    attack_type: Mapped[str | None] = mapped_column(String(20))
    roles: Mapped[str | None] = mapped_column(String(100))
    image_url: Mapped[str | None] = mapped_column(String(500))

    picks: Mapped[list["DraftPick"]] = relationship(back_populates="hero")


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    localized_name: Mapped[str] = mapped_column(String(150), nullable=False)
    image_url: Mapped[str | None] = mapped_column(String(500))
    cost: Mapped[int] = mapped_column(Integer, default=0)


class Draft(Base):
    __tablename__ = "drafts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    title: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    user: Mapped["User"] = relationship(back_populates="drafts")
    picks: Mapped[list["DraftPick"]] = relationship(
        back_populates="draft", cascade="all, delete-orphan"
    )


class DraftPick(Base):
    __tablename__ = "draft_picks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("drafts.id"), nullable=False)
    hero_id: Mapped[int] = mapped_column(ForeignKey("heroes.id"), nullable=False)
    team: Mapped[str] = mapped_column(String(10), nullable=False)
    role: Mapped[str | None] = mapped_column(String(30))
    pick_order: Mapped[int] = mapped_column(Integer, nullable=False)

    draft: Mapped["Draft"] = relationship(back_populates="picks")
    hero: Mapped["Hero"] = relationship(back_populates="picks")
    items: Mapped[list["DraftPickItem"]] = relationship(
        back_populates="pick", cascade="all, delete-orphan",
        order_by="DraftPickItem.slot"
    )


class DraftPickItem(Base):
    __tablename__ = "draft_pick_items"
    __table_args__ = (
        UniqueConstraint("draft_pick_id", "slot", name="uq_pick_inventory_slot"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    draft_pick_id: Mapped[int] = mapped_column(
        ForeignKey("draft_picks.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), nullable=False)
    slot: Mapped[int] = mapped_column(Integer, nullable=False)

    pick: Mapped["DraftPick"] = relationship(back_populates="items")
    item: Mapped["Item"] = relationship()
