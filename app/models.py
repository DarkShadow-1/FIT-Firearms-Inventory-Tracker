from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, false as sa_false,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .crypto import EncryptedString


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


# --------------------------------------------------------------------------
# Lookup (drop-down) tables
# --------------------------------------------------------------------------
class LookupMixin:
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    def __str__(self) -> str:  # pragma: no cover
        return self.name


class Style(LookupMixin, Base):
    __tablename__ = "styles"
    __table_args__ = (UniqueConstraint("name"),)


class Manufacturer(LookupMixin, Base):
    __tablename__ = "manufacturers"
    __table_args__ = (UniqueConstraint("name"),)


class Finish(LookupMixin, Base):
    __tablename__ = "finishes"
    __table_args__ = (UniqueConstraint("name"),)


class Caliber(LookupMixin, Base):
    __tablename__ = "calibers"
    __table_args__ = (UniqueConstraint("name"),)


class Action(LookupMixin, Base):
    __tablename__ = "actions"
    __table_args__ = (UniqueConstraint("name"),)


class GripMaterial(LookupMixin, Base):
    __tablename__ = "grip_materials"
    __table_args__ = (UniqueConstraint("name"),)


class Location(LookupMixin, Base):
    __tablename__ = "locations"
    __table_args__ = (UniqueConstraint("name"),)


class SightType(LookupMixin, Base):
    __tablename__ = "sight_types"
    __table_args__ = (UniqueConstraint("name"),)


class OpticManufacturer(LookupMixin, Base):
    __tablename__ = "optic_manufacturers"
    __table_args__ = (UniqueConstraint("name"),)


class Seller(LookupMixin, Base):
    __tablename__ = "sellers"
    __table_args__ = (UniqueConstraint("name"),)
    city_state: Mapped[Optional[str]] = mapped_column(String(200))


class ThreadSize(LookupMixin, Base):
    __tablename__ = "thread_sizes"
    __table_args__ = (UniqueConstraint("name"),)
    description: Mapped[Optional[str]] = mapped_column(String(300))  # common calibers / platforms


class LightManufacturer(LookupMixin, Base):
    __tablename__ = "light_manufacturers"
    __table_args__ = (UniqueConstraint("name"),)


class LightModel(LookupMixin, Base):
    __tablename__ = "light_models"
    __table_args__ = (UniqueConstraint("light_manufacturer_id", "name"),)
    light_manufacturer_id: Mapped[int] = mapped_column(
        ForeignKey("light_manufacturers.id", ondelete="RESTRICT"))
    light_manufacturer: Mapped[LightManufacturer] = relationship(lazy="joined")

    @property
    def parent_id(self) -> int:
        return self.light_manufacturer_id


class OpticModel(LookupMixin, Base):
    __tablename__ = "optic_models"
    __table_args__ = (UniqueConstraint("optic_manufacturer_id", "name"),)
    optic_manufacturer_id: Mapped[int] = mapped_column(
        ForeignKey("optic_manufacturers.id", ondelete="RESTRICT"))
    optic_manufacturer: Mapped[OpticManufacturer] = relationship(lazy="joined")

    @property
    def parent_id(self) -> int:
        return self.optic_manufacturer_id


# --------------------------------------------------------------------------
# Firearms
# --------------------------------------------------------------------------
class Firearm(Base):
    __tablename__ = "firearms"

    id: Mapped[int] = mapped_column(primary_key=True)
    record_number: Mapped[str] = mapped_column(String(10), unique=True)

    style_id: Mapped[Optional[int]] = mapped_column(ForeignKey("styles.id"))
    manufacturer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("manufacturers.id"))
    model: Mapped[str] = mapped_column(String(200), default="")
    serial_number: Mapped[Optional[str]] = mapped_column(EncryptedString)
    finish_id: Mapped[Optional[int]] = mapped_column(ForeignKey("finishes.id"))
    caliber_id: Mapped[Optional[int]] = mapped_column(ForeignKey("calibers.id"))
    action_id: Mapped[Optional[int]] = mapped_column(ForeignKey("actions.id"))
    grip_material_id: Mapped[Optional[int]] = mapped_column(ForeignKey("grip_materials.id"))
    barrel_length: Mapped[Optional[str]] = mapped_column(String(50))
    capacity: Mapped[Optional[str]] = mapped_column(String(50))
    location_id: Mapped[Optional[int]] = mapped_column(ForeignKey("locations.id"))
    seller_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sellers.id"))
    city_state: Mapped[Optional[str]] = mapped_column(String(200))
    date_purchased: Mapped[Optional[date]] = mapped_column(Date)
    price_paid: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2))
    sight_type_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sight_types.id"))
    optic_model_id: Mapped[Optional[int]] = mapped_column(ForeignKey("optic_models.id"))
    optic_serial: Mapped[Optional[str]] = mapped_column(EncryptedString)
    optic_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2))
    # Barrel
    ported: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    compensated: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    threaded_barrel: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    thread_size_id: Mapped[Optional[int]] = mapped_column(ForeignKey("thread_sizes.id"))
    # Light / laser
    light_model_id: Mapped[Optional[int]] = mapped_column(ForeignKey("light_models.id"))
    light_serial: Mapped[Optional[str]] = mapped_column(EncryptedString)
    light_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2))
    # Accessory-page category for the sight/scope and light/laser on this firearm
    # Shown on the Accessories page: own name, location (blank = the firearm's) and notes
    optic_name: Mapped[Optional[str]] = mapped_column(String(200))
    optic_location_id: Mapped[Optional[int]] = mapped_column(ForeignKey("locations.id"))
    optic_notes: Mapped[Optional[str]] = mapped_column(Text)
    light_name: Mapped[Optional[str]] = mapped_column(String(200))
    light_location_id: Mapped[Optional[int]] = mapped_column(ForeignKey("locations.id"))
    light_notes: Mapped[Optional[str]] = mapped_column(Text)
    optic_category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("accessory_categories.id"))
    light_category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("accessory_categories.id"))

    accessories_text: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    unique_marks: Mapped[Optional[str]] = mapped_column(Text)

    year_of_manufacture: Mapped[Optional[int]] = mapped_column(Integer)
    condition_grade: Mapped[Optional[str]] = mapped_column(String(100))
    cr_eligible: Mapped[bool] = mapped_column(Boolean, default=False)
    prior_owners: Mapped[Optional[str]] = mapped_column(Text)

    is_sold: Mapped[bool] = mapped_column(Boolean, default=False)
    sold_to: Mapped[Optional[str]] = mapped_column(String(200))
    sold_date: Mapped[Optional[date]] = mapped_column(Date)
    sold_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    style: Mapped[Optional[Style]] = relationship(lazy="joined")
    manufacturer: Mapped[Optional[Manufacturer]] = relationship(lazy="joined")
    finish: Mapped[Optional[Finish]] = relationship(lazy="joined")
    caliber: Mapped[Optional[Caliber]] = relationship(lazy="joined")
    action: Mapped[Optional[Action]] = relationship(lazy="joined")
    grip_material: Mapped[Optional[GripMaterial]] = relationship(lazy="joined")
    location: Mapped[Optional[Location]] = relationship(lazy="joined", foreign_keys=[location_id])
    optic_location: Mapped[Optional[Location]] = relationship(lazy="joined", foreign_keys=[optic_location_id])
    light_location: Mapped[Optional[Location]] = relationship(lazy="joined", foreign_keys=[light_location_id])
    seller: Mapped[Optional[Seller]] = relationship(lazy="joined")
    sight_type: Mapped[Optional[SightType]] = relationship(lazy="joined")
    optic_model: Mapped[Optional[OpticModel]] = relationship(lazy="joined")
    thread_size: Mapped[Optional[ThreadSize]] = relationship(lazy="joined")
    light_model: Mapped[Optional[LightModel]] = relationship(lazy="joined")
    optic_category: Mapped[Optional["AccessoryCategory"]] = relationship(
        lazy="joined", foreign_keys=[optic_category_id])
    light_category: Mapped[Optional["AccessoryCategory"]] = relationship(
        lazy="joined", foreign_keys=[light_category_id])

    photos: Mapped[list["Photo"]] = relationship(
        back_populates="firearm", cascade="all, delete-orphan",
        order_by="Photo.id", lazy="selectin")
    documents: Mapped[list["Document"]] = relationship(
        back_populates="firearm", cascade="all, delete-orphan",
        order_by="Document.id", lazy="selectin")
    accessories: Mapped[list["Accessory"]] = relationship(
        back_populates="firearm", order_by="Accessory.name", lazy="selectin")
    # Photos of its sight/scope and light/laser (4.6). They move with the item: onto the firearm when
    # an accessory is installed, back onto the accessory when it goes to storage.
    slot_photos: Mapped[list["AccessoryPhoto"]] = relationship(
        back_populates="firearm", cascade="all, delete-orphan", passive_deletes=True,
        order_by="AccessoryPhoto.id", lazy="selectin")

    def mounted_photos(self, slot: str) -> list["AccessoryPhoto"]:
        return [p for p in self.slot_photos if p.slot == slot]

    def mounted_datasheet_photos(self, slot: str) -> list[Optional["AccessoryPhoto"]]:
        return datasheet_list(self.mounted_photos(slot))

    def mounted_list_photo(self, slot: str) -> Optional["AccessoryPhoto"]:
        return list_photo_of(self.mounted_photos(slot))

    @property
    def slots_with_photos(self) -> list[tuple[str, str]]:
        """(slot, name) of its sight/scope and light/laser that have photos."""
        have = {p.slot for p in self.slot_photos}
        return [(s, n) for s, n in (("optic", self.optic_name or "Sight / Scope"),
                                    ("light", self.light_name or "Light / Laser")) if s in have]
    work_records: Mapped[list["WorkRecord"]] = relationship(
        back_populates="firearm", cascade="all, delete-orphan",
        order_by="(WorkRecord.date_done, WorkRecord.id)", lazy="selectin")

    # ---- derived values (workbook columns AB, AC, AD) ----
    @property
    def accessories_cost(self) -> Optional[Decimal]:
        """Cost of the separate accessories linked to this firearm (magazines, holsters…)."""
        costs = [a.line_cost for a in self.accessories if a.cost is not None]
        return sum(costs, Decimal("0")) if costs else None

    @property
    def work_cost(self) -> Optional[Decimal]:
        """Cost of the work performed (machining, milling, coating, porting…)."""
        costs = [w.cost for w in self.work_records if w.cost is not None]
        return sum(costs, Decimal("0")) if costs else None

    @property
    def work_text(self) -> str:
        """One line per job, for the CSV export."""
        return "; ".join(w.summary for w in self.work_records)

    @property
    def total_cost(self) -> Optional[Decimal]:
        """Gun + sight/scope + light/laser + linked accessories + work performed."""
        parts = [self.price_paid, self.optic_cost, self.light_cost, self.accessories_cost, self.work_cost]
        if all(p is None for p in parts):
            return None
        return sum((p or Decimal("0") for p in parts), Decimal("0"))

    @property
    def manufacturer_name(self) -> str:
        return self.manufacturer.name if self.manufacturer else ""

    @property
    def title(self) -> str:
        return f"{self.manufacturer_name} {self.model or ''}".strip()

    @property
    def optic_manufacturer_name(self) -> str:
        return self.optic_model.optic_manufacturer.name if self.optic_model else ""

    @property
    def optic_model_name(self) -> str:
        return self.optic_model.name if self.optic_model else ""

    @property
    def light_manufacturer_name(self) -> str:
        return self.light_model.light_manufacturer.name if self.light_model else ""

    @property
    def light_model_name(self) -> str:
        return self.light_model.name if self.light_model else ""

    @property
    def light_text(self) -> str:
        return f"{self.light_manufacturer_name} {self.light_model_name}".strip()

    @property
    def thread_size_name(self) -> str:
        return self.thread_size.name if self.thread_size else ""

    @property
    def sight_text(self) -> str:
        return f"{self.optic_manufacturer_name} {self.optic_model_name}".strip()

    def datasheet_photos(self) -> list[Optional["Photo"]]:
        slots: list[Optional[Photo]] = [None, None, None]
        for p in self.photos:
            if p.datasheet_slot in (1, 2, 3):
                slots[p.datasheet_slot - 1] = p
        return slots



class WorkRecord(Base):
    """Work performed on a firearm by a gunsmith or shop: machining, milling, coating, porting…"""
    __tablename__ = "work_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    firearm_id: Mapped[int] = mapped_column(ForeignKey("firearms.id", ondelete="CASCADE"), index=True)
    company: Mapped[Optional[str]] = mapped_column(String(200))
    work: Mapped[Optional[str]] = mapped_column(Text)
    date_done: Mapped[Optional[date]] = mapped_column(Date)
    cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2))

    firearm: Mapped["Firearm"] = relationship(back_populates="work_records")

    @property
    def summary(self) -> str:
        bits = [self.date_done.strftime("%m/%d/%Y") if self.date_done else "", self.company or "",
                self.work or "", f"${self.cost:,.2f}" if self.cost is not None else ""]
        return " – ".join(b for b in bits if b)

class Photo(Base):
    __tablename__ = "photos"
    __table_args__ = (UniqueConstraint("firearm_id", "datasheet_slot"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    firearm_id: Mapped[int] = mapped_column(ForeignKey("firearms.id", ondelete="CASCADE"))
    original_name: Mapped[str] = mapped_column(String(300))
    path: Mapped[str] = mapped_column(String(300))          # full-size, relative to media dir
    display_path: Mapped[str] = mapped_column(String(300))  # ~1600px JPEG for screen/PDF
    thumb_path: Mapped[str] = mapped_column(String(300))    # ~320px JPEG
    caption: Mapped[Optional[str]] = mapped_column(String(300))
    datasheet_slot: Mapped[Optional[int]] = mapped_column(Integer)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    firearm: Mapped[Firearm] = relationship(back_populates="photos")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    firearm_id: Mapped[int] = mapped_column(ForeignKey("firearms.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(50), default="receipt")
    original_name: Mapped[str] = mapped_column(String(300))
    path: Mapped[str] = mapped_column(String(300))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    firearm: Mapped[Firearm] = relationship(back_populates="documents")


def datasheet_list(photos) -> list:
    """Datasheet Photo 1, 2, 3 of a list of accessory photos (None where not set)."""
    slots: list = [None, None, None]
    for p in photos:
        if p.datasheet_slot in (1, 2, 3):
            slots[p.datasheet_slot - 1] = p
    return slots


def list_photo_of(photos):
    """The thumbnail: Datasheet photo 1, else another datasheet photo, else the first photo."""
    ds = datasheet_list(photos)
    return ds[0] or next((p for p in ds if p), None) or (photos[0] if photos else None)


class AccessoryPhoto(Base):
    """A photo of an accessory (4.1): either its own (uploaded on the accessory's page, stored under
    media/accessories/<id>/) or one of a firearm's photos it uses as well (photo_id) – the same file,
    not a copy, so it disappears from the accessory if the firearm's photo is deleted."""
    __tablename__ = "accessory_photos"
    __table_args__ = (UniqueConstraint("accessory_id", "datasheet_slot"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # A separate accessory's photo (accessory_id), or – 4.6 – a photo of a firearm's sight/scope or
    # light/laser (firearm_id + slot "optic" / "light").
    accessory_id: Mapped[Optional[int]] = mapped_column(ForeignKey("accessories.id", ondelete="CASCADE"))
    firearm_id: Mapped[Optional[int]] = mapped_column(ForeignKey("firearms.id", ondelete="CASCADE"), index=True)
    slot: Mapped[Optional[str]] = mapped_column(String(10))
    photo_id: Mapped[Optional[int]] = mapped_column(ForeignKey("photos.id", ondelete="CASCADE"))
    original_name: Mapped[Optional[str]] = mapped_column(String(300))
    own_path: Mapped[Optional[str]] = mapped_column("path", String(300))
    own_display_path: Mapped[Optional[str]] = mapped_column("display_path", String(300))
    own_thumb_path: Mapped[Optional[str]] = mapped_column("thumb_path", String(300))
    own_caption: Mapped[Optional[str]] = mapped_column("caption", String(300))
    datasheet_slot: Mapped[Optional[int]] = mapped_column(Integer)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    accessory: Mapped[Optional["Accessory"]] = relationship(back_populates="photos")
    firearm: Mapped[Optional["Firearm"]] = relationship(back_populates="slot_photos", foreign_keys=[firearm_id])
    photo: Mapped[Optional[Photo]] = relationship(lazy="joined")

    @property
    def borrowed(self) -> bool:
        return self.photo_id is not None

    # The same names as Photo, so templates, the PDF engine and rotating work with either.
    @property
    def path(self) -> str:
        return self.photo.path if self.photo else self.own_path

    @path.setter
    def path(self, v):
        self.own_path = v

    @property
    def display_path(self) -> str:
        return self.photo.display_path if self.photo else self.own_display_path

    @display_path.setter
    def display_path(self, v):
        self.own_display_path = v

    @property
    def thumb_path(self) -> str:
        return self.photo.thumb_path if self.photo else self.own_thumb_path

    @thumb_path.setter
    def thumb_path(self, v):
        self.own_thumb_path = v

    @property
    def caption(self) -> Optional[str]:
        return self.own_caption if self.own_caption is not None or not self.photo else self.photo.caption

    @property
    def name(self) -> str:
        return (self.photo.original_name if self.photo else self.original_name) or "photo"


class AccessoryCategory(LookupMixin, Base):
    __tablename__ = "accessory_categories"
    __table_args__ = (UniqueConstraint("name"),)
    # 4.8: accessories in this category count as sights / scopes or lights / lasers in the valuation
    is_sight: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    is_light: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())


class Accessory(Base):
    __tablename__ = "accessories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("accessory_categories.id"))
    manufacturer: Mapped[Optional[str]] = mapped_column(String(200))
    model: Mapped[Optional[str]] = mapped_column(String(200))
    serial_number: Mapped[Optional[str]] = mapped_column(EncryptedString)
    cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2))   # price paid per item
    quantity: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    location_id: Mapped[Optional[int]] = mapped_column(ForeignKey("locations.id"))
    firearm_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("firearms.id", ondelete="SET NULL"))
    notes: Mapped[Optional[str]] = mapped_column(Text)

    category: Mapped[Optional[AccessoryCategory]] = relationship(lazy="joined")
    location: Mapped[Optional[Location]] = relationship(lazy="joined")
    firearm: Mapped[Optional[Firearm]] = relationship(back_populates="accessories", lazy="joined")
    photos: Mapped[list["AccessoryPhoto"]] = relationship(
        back_populates="accessory", cascade="all, delete-orphan", lazy="selectin",
        order_by="AccessoryPhoto.id")

    def datasheet_photos(self) -> list[Optional["AccessoryPhoto"]]:
        return datasheet_list(self.photos)

    @property
    def list_photo(self) -> Optional["AccessoryPhoto"]:
        """The thumbnail for lists: Datasheet photo 1, else the first photo (4.1)."""
        return list_photo_of(self.photos)

    @property
    def qty(self) -> int:
        return self.quantity or 1

    @property
    def line_cost(self) -> Optional[Decimal]:
        """Quantity × price paid each."""
        return None if self.cost is None else self.cost * self.qty

    @property
    def effective_location(self):
        """Its own location, or the firearm's when it's assigned to one and has none of its own."""
        return self.location or (self.firearm.location if self.firearm else None)

    @property
    def category_name(self) -> str:
        return self.category.name if self.category else ""

    @property
    def description(self) -> str:
        """e.g. "Surefire X300U (Light)" – used on datasheets and lists."""
        extra = " ".join(p for p in (self.manufacturer, self.model) if p)
        text = self.name + (f" – {extra}" if extra and extra.lower() not in self.name.lower() else "")
        return text


class AmmoBrand(LookupMixin, Base):
    __tablename__ = "ammo_brands"
    __table_args__ = (UniqueConstraint("name"),)


class AmmoLoad(LookupMixin, Base):
    """Load (grain / type), e.g. 124gr FMJ."""
    __tablename__ = "ammo_loads"
    __table_args__ = (UniqueConstraint("name"),)


class Ammo(Base):
    __tablename__ = "ammo"

    id: Mapped[int] = mapped_column(primary_key=True)
    caliber_id: Mapped[Optional[int]] = mapped_column(ForeignKey("calibers.id"))
    brand_id: Mapped[Optional[int]] = mapped_column(ForeignKey("ammo_brands.id"))
    load_id: Mapped[Optional[int]] = mapped_column(ForeignKey("ammo_loads.id"))
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    location_id: Mapped[Optional[int]] = mapped_column(ForeignKey("locations.id"))
    notes: Mapped[Optional[str]] = mapped_column(Text)

    caliber: Mapped[Optional[Caliber]] = relationship(lazy="joined")
    location: Mapped[Optional[Location]] = relationship(lazy="joined")
    brand_item: Mapped[Optional[AmmoBrand]] = relationship(lazy="joined")
    load_item: Mapped[Optional[AmmoLoad]] = relationship(lazy="joined")

    # Names, for the spreadsheet export, search and the audit log (4.2: brand and load are lists).
    @property
    def brand(self) -> Optional[str]:
        return self.brand_item.name if self.brand_item else None

    @property
    def load(self) -> Optional[str]:
        return self.load_item.name if self.load_item else None


# --------------------------------------------------------------------------
# System tables
# --------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)



class ItemHistory(Base):
    """Where an accessory, or a firearm's sight/scope or light/laser, has been.
    Rows follow the item when it moves between storage and a firearm."""
    __tablename__ = "item_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    accessory_id: Mapped[Optional[int]] = mapped_column(ForeignKey("accessories.id", ondelete="SET NULL"), index=True)
    firearm_id: Mapped[Optional[int]] = mapped_column(ForeignKey("firearms.id", ondelete="SET NULL"), index=True)
    slot: Mapped[Optional[str]] = mapped_column(String(10))       # "optic" / "light" when on a firearm
    text: Mapped[str] = mapped_column(String(400))

class SigninFailure(Base):
    """Failed sign-ins, per username and per IP address, for the sign-in lockout (FIT 2.2).
    Times are Unix seconds. Not part of Transfer files or Reset."""
    __tablename__ = "signin_failures"

    kind: Mapped[str] = mapped_column(String(10), primary_key=True)     # "user" / "ip"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    last_failed: Mapped[float] = mapped_column(Float, default=0)
    blocked_until: Mapped[float] = mapped_column(Float, default=0)


class SigninAttempt(Base):
    """One failed or refused sign-in (Admin → Failed sign-ins). Kept for 90 days (FIT 2.2)."""
    __tablename__ = "signin_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    username: Mapped[str] = mapped_column(String(200))
    ip: Mapped[str] = mapped_column(String(200), index=True)
    outcome: Mapped[str] = mapped_column(String(20))      # wrong / locked (this one locked it) / refused


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    action: Mapped[str] = mapped_column(String(30))
    table_name: Mapped[Optional[str]] = mapped_column(String(60))
    record_id: Mapped[Optional[int]] = mapped_column(Integer)
    summary: Mapped[Optional[str]] = mapped_column(String(300))
    before: Mapped[Optional[dict]] = mapped_column(JSON)
    after: Mapped[Optional[dict]] = mapped_column(JSON)


class AppMeta(Base):
    __tablename__ = "app_meta"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Optional[str]] = mapped_column(Text)
