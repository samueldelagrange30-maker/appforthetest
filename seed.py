from datetime import date, datetime, timedelta
import random

from sqlmodel import select

from db import engine, get_session, init_db
from models import (
    Criticality, Equipment, Location, MaintenancePlan, Part, PeriodUnit,
    Priority, Technician, WorkOrder, WOStatus, WOType,
)
from services import compute_next_due, next_wo_number


def seed():
    init_db()
    with get_session() as s:
        if s.exec(select(Equipment)).first():
            print("Base déjà initialisée.")
            return

        usine = Location(code="S01", name="Usine Nord")
        s.add(usine); s.commit(); s.refresh(usine)
        ateliers = []
        for code, name in [("A01", "Atelier Presses"), ("A02", "Atelier Conditionnement")]:
            loc = Location(code=code, name=name, parent_id=usine.id)
            s.add(loc); ateliers.append(loc)
        s.commit()

        techs = [
            Technician(name="Dupont Marc", trade="Mécanique", hourly_cost=48),
            Technician(name="Nadia Ferrand", trade="Électricité", hourly_cost=52),
            Technician(name="Sofiane Kaci", trade="Automatisme", hourly_cost=60),
        ]
        s.add_all(techs); s.commit()

        equipments = []
        specs = [
            ("PRS-001", "Presse hydraulique 200T", Criticality.A, 0),
            ("PRS-002", "Presse hydraulique 120T", Criticality.B, 0),
            ("CVR-001", "Convoyeur principal", Criticality.A, 1),
            ("CMP-001", "Compresseur d'air", Criticality.A, 0),
            ("ETQ-001", "Étiqueteuse", Criticality.C, 1),
        ]
        for tag, name, crit, idx in specs:
            eq =