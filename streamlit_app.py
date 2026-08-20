from datetime import date, datetime
from enum import Enum
from typing import Optional, List
from sqlmodel import SQLModel, Field, Relationship


# ---------- Énumérations métier ----------
class Criticality(str, Enum):
    A = "A - Critique"
    B = "B - Important"
    C = "C - Secondaire"


class EquipStatus(str, Enum):
    RUNNING = "En service"
    STOPPED = "Arrêt"
    MAINTENANCE = "En maintenance"
    RETIRED = "Rebuté"


class WOType(str, Enum):
    CORRECTIVE = "Correctif"
    PREVENTIVE = "Préventif"
    IMPROVEMENT = "Amélioration"


class WOStatus(str, Enum):
    REQUESTED = "Demande"
    PLANNED = "Planifié"
    IN_PROGRESS = "En cours"
    DONE = "Terminé"
    CLOSED = "Clôturé"
    CANCELLED = "Annulé"


class Priority(str, Enum):
    P1 = "1 - Urgente"
    P2 = "2 - Haute"
    P3 = "3 - Normale"
    P4 = "4 - Basse"


class PeriodUnit(str, Enum):
    DAY = "jours"
    WEEK = "semaines"
    MONTH = "mois"
    HOUR_METER = "heures compteur"


# ---------- Tables ----------
class Location(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(index=True, unique=True)
    name: str
    parent_id: Optional[int] = Field(default=None, foreign_key="location.id")

    equipments: List["Equipment"] = Relationship(back_populates="location")


class Equipment(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    tag: str = Field(index=True, unique=True)          # ex: PMP-001
    name: str
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    serial_number: Optional[str] = None
    commissioning_date: Optional[date] = None
    criticality: Criticality = Criticality.C
    status: EquipStatus = EquipStatus.RUNNING
    hour_meter: float = 0.0                            # compteur horaire
    location_id: Optional[int] = Field(default=None, foreign_key="location.id")
    parent_id: Optional[int] = Field(default=None, foreign_key="equipment.id")

    location: Optional[Location] = Relationship(back_populates="equipments")
    work_orders: List["WorkOrder"] = Relationship(back_populates="equipment")
    plans: List["MaintenancePlan"] = Relationship(back_populates="equipment")


class Technician(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    trade: str = "Mécanique"        # Méca / Élec / Auto / ...
    hourly_cost: float = 45.0
    active: bool = True


class MaintenancePlan(SQLModel, table=True):
    """Gamme de maintenance préventive attachée à un équipement."""
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    equipment_id: int = Field(foreign_key="equipment.id")
    tasks: str = ""                                     # checklist (texte / markdown)
    period_value: int = 30
    period_unit: PeriodUnit = PeriodUnit.DAY
    estimated_hours: float = 1.0
    last_done: Optional[date] = None
    next_due: Optional[date] = None
    last_done_meter: Optional[float] = None
    active: bool = True

    equipment: Optional[Equipment] = Relationship(back_populates="plans")


class WorkOrder(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    number: str = Field(index=True, unique=True)         # OT-2025-0001
    title: str
    description: str = ""
    wo_type: WOType = WOType.CORRECTIVE
    status: WOStatus = WOStatus.REQUESTED
    priority: Priority = Priority.P3
    equipment_id: int = Field(foreign_key="equipment.id")
    plan_id: Optional[int] = Field(default=None, foreign_key="maintenanceplan.id")
    technician_id: Optional[int] = Field(default=None, foreign_key="technician.id")

    created_at: datetime = Field(default_factory=datetime.now)
    planned_date: Optional[date] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    downtime_hours: float = 0.0        # indispo machine -> MTTR / dispo
    labor_hours: float = 0.0
    parts_cost: float = 0.0
    labor_cost: float = 0.0
    report: str = ""

    equipment: Optional[Equipment] = Relationship(back_populates="work_orders")


class Part(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    reference: str = Field(index=True, unique=True)
    name: str
    unit: str = "U"
    unit_price: float = 0.0
    stock_qty: float = 0.0
    min_qty: float = 0.0
    storage_bin: Optional[str] = None


class StockMove(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    part_id: int = Field(foreign_key="part.id")
    work_order_id: Optional[int] = Field(default=None, foreign_key="workorder.id")
    qty: float = 0.0                 # >0 entrée, <0 sortie
    moved_at: datetime = Field(default_factory=datetime.now)
    note: str = ""