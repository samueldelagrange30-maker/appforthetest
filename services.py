from datetime import date, datetime, timedelta
from typing import Optional

from sqlmodel import Session, select

from models import (
    Equipment, EquipStatus, MaintenancePlan, Part, PeriodUnit, Priority,
    StockMove, Technician, WorkOrder, WOStatus, WOType,
)


# ---------- Numérotation ----------
def next_wo_number(s: Session) -> str:
    year = date.today().year
    n = len(s.exec(select(WorkOrder).where(WorkOrder.number.like(f"OT-{year}-%"))).all())
    return f"OT-{year}-{n + 1:04d}"


# ---------- Ordres de travail ----------
def create_work_order(s: Session, **kwargs) -> WorkOrder:
    wo = WorkOrder(number=next_wo_number(s), **kwargs)
    s.add(wo)
    s.commit()
    s.refresh(wo)
    return wo


def start_work_order(s: Session, wo_id: int) -> None:
    wo = s.get(WorkOrder, wo_id)
    wo.status = WOStatus.IN_PROGRESS
    wo.started_at = wo.started_at or datetime.now()
    eq = s.get(Equipment, wo.equipment_id)
    if eq and eq.status == EquipStatus.RUNNING:
        eq.status = EquipStatus.MAINTENANCE
    s.commit()


def close_work_order(
    s: Session, wo_id: int, labor_hours: float, downtime_hours: float,
    report: str, technician_id: Optional[int] = None,
) -> None:
    """Clôture : coûts, remise en service, recalage de la gamme préventive."""
    wo = s.get(WorkOrder, wo_id)
    wo.labor_hours = labor_hours
    wo.downtime_hours = downtime_hours
    wo.report = report
    wo.finished_at = datetime.now()
    wo.status = WOStatus.CLOSED
    if technician_id:
        wo.technician_id = technician_id

    tech = s.get(Technician, wo.technician_id) if wo.technician_id else None
    wo.labor_cost = labor_hours * (tech.hourly_cost if tech else 45.0)

    eq = s.get(Equipment, wo.equipment_id)
    if eq and eq.status == EquipStatus.MAINTENANCE:
        eq.status = EquipStatus.RUNNING

    if wo.plan_id:
        plan = s.get(MaintenancePlan, wo.plan_id)
        plan.last_done = date.today()
        plan.last_done_meter = eq.hour_meter if eq else None
        plan.next_due = compute_next_due(plan, from_date=date.today())

    s.commit()


# ---------- Préventif ----------
def compute_next_due(plan: MaintenancePlan, from_date: Optional[date] = None) -> Optional[date]:
    base = from_date or plan.last_done or date.today()
    if plan.period_unit == PeriodUnit.DAY:
        return base + timedelta(days=plan.period_value)
    if plan.period_unit == PeriodUnit.WEEK:
        return base + timedelta(weeks=plan.period_value)
    if plan.period_unit == PeriodUnit.MONTH:
        return base + timedelta(days=30 * plan.period_value)
    return None  # gammes au compteur : pas d'échéance calendaire


def generate_preventive_wos(s: Session, horizon_days: int = 14) -> list[WorkOrder]:
    """Génère les OT préventifs dus (calendaire ou compteur) sans doublon."""
    limit = date.today() + timedelta(days=horizon_days)
    created: list[WorkOrder] = []

    for plan in s.exec(select(MaintenancePlan).where(MaintenancePlan.active)).all():
        eq = s.get(Equipment, plan.equipment_id)

        if plan.period_unit == PeriodUnit.HOUR_METER:
            base = plan.last_done_meter or 0.0
            due = (eq.hour_meter or 0) >= base + plan.period_value
            due_date = date.today()
        else:
            plan.next_due = plan.next_due or compute_next_due(plan)
            due = plan.next_due is not None and plan.next_due <= limit
            due_date = plan.next_due

        if not due:
            continue

        # anti-doublon : un OT déjà ouvert pour cette gamme ?
        open_wo = s.exec(
            select(WorkOrder).where(
                WorkOrder.plan_id == plan.id,
                WorkOrder.status.not_in([WOStatus.CLOSED, WOStatus.CANCELLED]),
            )
        ).first()
        if open_wo:
            continue

        created.append(create_work_order(
            s,
            title=f"{plan.name} — {eq.tag}",
            description=plan.tasks,
            wo_type=WOType.PREVENTIVE,
            status=WOStatus.PLANNED,
            priority=Priority.P3,
            equipment_id=plan.equipment_id,
            plan_id=plan.id,
            planned_date=due_date,
        ))
    return created


# ---------- Stock ----------
def consume_part(s: Session, part_id: int, qty: float, wo_id: Optional[int] = None) -> None:
    part = s.get(Part, part_id)
    part.stock_qty -= qty
    s.add(StockMove(part_id=part_id, qty=-qty, work_order_id=wo_id, note="Sortie sur OT"))
    if wo_id:
        wo = s.get(WorkOrder, wo_id)
        wo.parts_cost += qty * part.unit_price
    s.commit()


def receive_part(s: Session, part_id: int, qty: float, note: str = "Réception") -> None:
    part = s.get(Part, part_id)
    part.stock_qty += qty
    s.add(StockMove(part_id=part_id, qty=qty, note=note))
    s.commit()


# ---------- Indicateurs ----------
def kpis(s: Session, days: int = 90) -> dict:
    since = datetime.now() - timedelta(days=days)
    wos = s.exec(select(WorkOrder).where(WorkOrder.created_at >= since)).all()
    equipments = s.exec(select(Equipment)).all()

    failures = [w for w in wos if w.wo_type == WOType.CORRECTIVE and w.status == WOStatus.CLOSED]
    downtime = sum(w.downtime_hours for w in failures)
    nb_fail = len(failures)

    period_hours = days * 24 * max(len(equipments), 1)
    mttr = downtime / nb_fail if nb_fail else 0.0
    mtbf = (period_hours - downtime) / nb_fail if nb_fail else 0.0
    availability = (period_hours - downtime) / period_hours * 100 if period_hours else 100.0

    prev = [w for w in wos if w.wo_type == WOType.PREVENTIVE]
    prev_done = [w for w in prev if w.status == WOStatus.CLOSED]

    return {
        "OT créés": len(wos),
        "Backlog (non clôturés)": sum(
            1 for w in wos if w.status not in (WOStatus.CLOSED, WOStatus.CANCELLED)
        ),
        "MTTR (h)": round(mttr, 2),
        "MTBF (h)": round(mtbf, 1),
        "Disponibilité (%)": round(availability, 2),
        "Respect préventif (%)": round(len(prev_done) / len(prev) * 100, 1) if prev else 100.0,
        "Coût total (€)": round(sum(w.labor_cost + w.parts_cost for w in wos), 2),
        "Pièces sous stock mini": sum(
            1 for p in s.exec(select(Part)).all() if p.stock_qty < p.min_qty
        ),
    }