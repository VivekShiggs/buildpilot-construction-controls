"""Seed a realistic Primavera-style planning programme for the demo workspace.

Usage:
    .venv/bin/python -m backend.app.seed_planning            # skip if RIV-001 already has activities
    .venv/bin/python -m backend.app.seed_planning --force    # replace the RIV-001 planning programme

Creates: calendars + exceptions, WBS tree, activity codes, 64 activities with
FS/SS/FF logic and lag, resource pool + assignments, cost allocations linked to
the approved BOQ, linked approved expenses, an approved primary baseline, an
approved progress update, pending/rejected updates, delay events with a TIA
result, what-if and recovery scenarios, and EVM snapshots.

Nothing outside the planning module is replaced: existing projects, budgets,
BOQ lines, LPOs, suppliers, users and non-planning expenses are preserved.
Approved/paid RIV-001 expenses are linked to their BOQ line via budget_item_id,
and a small number of additional approved valuation expenses are added so the
EVM position sits close to the earned value.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .database import SessionLocal, init_db
from .models import (
    Budget,
    BudgetItem,
    Company,
    Expense,
    LPO,
    Membership,
    PlanActivity,
    PlanActivityCodeAssignment,
    PlanActivityCodeType,
    PlanActivityCodeValue,
    PlanBaseline,
    PlanBaselineActivity,
    PlanBaselineRelationship,
    PlanCalendar,
    PlanCalendarException,
    PlanCostAllocation,
    PlanDelayEvent,
    PlanDelayEventActivity,
    PlanEvmSnapshot,
    PlanProgressEntry,
    PlanProgressUpdate,
    PlanProjectSettings,
    PlanRelationship,
    PlanResource,
    PlanResourceAssignment,
    PlanScenario,
    PlanScheduleRun,
    PlanWbsNode,
    Project,
    utcnow,
)
from .seed import DEMO_SLUG
from .services.planning import analysis, controls
from .services.planning.core import calendar_specs, ensure_setup, schedule_project

TARGET_PROJECT = "RIV-001"

# --------------------------------------------------------------------------- #
# WBS (code, parent code, name, description)
# --------------------------------------------------------------------------- #
WBS_SPECS: List[Tuple[str, Optional[str], str, str]] = [
    ("1", None, "Preliminaries & site setup", "Mobilisation, site setup, welfare and inductions."),
    ("1.1", "1", "Site establishment & hoarding", "Site perimeter, hoarding, signage and gates."),
    ("1.2", "1", "Temporary services & welfare", "Temporary power, water, welfare and site logistics."),
    ("2", None, "Substructure", "Excavation, piling, foundations and podium structure."),
    ("2.1", "2", "Bulk excavation", "Bulk earthworks and spoil disposal."),
    ("2.2", "2", "Piling & foundations", "Piles, pile caps and ground beams to Blocks A & B."),
    ("2.3", "2", "Podium & basement", "Basement walls, podium slab, waterproofing and drainage."),
    ("3", None, "Superstructure", "Concrete frames, masonry and steelwork to Blocks A & B."),
    ("3.1", "3", "Block A frame", "Block A frame, upstand and masonry."),
    ("3.2", "3", "Block B frame", "Block B frame, steelwork and masonry."),
    ("4", None, "Envelope", "Facade, glazing, roofing and rooftop enclosure."),
    ("4.1", "4", "Facade & glazing", "Unitised facade and window installation."),
    ("4.2", "4", "Roofing & rooftop plant", "Roof build-ups and rooftop plant enclosure."),
    ("5", None, "MEP services", "Mechanical, electrical, lifts and vertical transport."),
    ("5.1", "5", "Mechanical services", "Pipework, ductwork, plant and lifts."),
    ("5.2", "5", "Electrical services", "Containment, switchgear, distribution and utilities."),
    ("6", None, "Finishes & fit-out", "Partitions, finishes, joinery, fit-out and snagging."),
    ("6.1", "6", "Internal finishes", "Partitions, screeds, painting, flooring and decoration."),
    ("6.2", "6", "Fit-out & joinery", "Doors, joinery, kitchens, bathrooms and second fix."),
    ("7", None, "External works & handover", "Landscaping, commissioning, demonstrations and handover."),
    ("7.1", "7", "Landscaping & externals", "Courtyard landscaping, drainage, car park and utilities."),
    ("7.2", "7", "Commissioning & handover", "Testing, commissioning, training, close-out and practical completion."),
]

# --------------------------------------------------------------------------- #
# Activities: code, name, WBS code, duration (working days), type,
#             discipline, stage
# --------------------------------------------------------------------------- #
CODE_TYPES = {
    "Discipline": [
        ("Civil", "Civil and groundworks", "#0e8b84"),
        ("Structural", "Concrete frame and structural steelwork", "#2c6bed"),
        ("Facade", "Facade, glazing and roofing", "#6d4ac9"),
        ("MEP", "Mechanical, electrical and lifts", "#d98b0a"),
        ("Finishes", "Finishes and fit-out", "#c53d3d"),
        ("External", "External works and commissioning", "#3f7d3a"),
    ],
    "Stage": [
        ("Construction", "Site construction activities", "#2c6bed"),
        ("Procurement", "Procurement and long-lead items", "#d98b0a"),
        ("Commissioning", "Testing and commissioning", "#6d4ac9"),
        ("Handover", "Demonstrations, close-out and handover", "#3f7d3a"),
    ],
}

ACTIVITY_SPECS: List[Tuple[str, str, str, int, str, str, str]] = [
    # Preliminaries
    ("A1010", "Site establishment and site hoarding", "1.1", 10, "task", "Civil", "Construction"),
    ("A1020", "Temporary services, welfare and site logistics", "1.2", 8, "task", "Civil", "Construction"),
    ("A1030", "Health, safety and environmental inductions", "1.1", 5, "task", "Civil", "Construction"),
    ("A1040", "Site ready for works", "1.2", 0, "milestone", "Civil", "Construction"),
    # Substructure
    ("A1110", "Bulk excavation and disposal", "2.1", 25, "task", "Civil", "Construction"),
    ("A1120", "Piling to Block A", "2.2", 20, "task", "Structural", "Construction"),
    ("A1130", "Piling to Block B", "2.2", 18, "task", "Structural", "Construction"),
    ("A1140", "Pile caps and ground beams — Block A", "2.2", 20, "task", "Structural", "Construction"),
    ("A1150", "Pile caps and ground beams — Block B", "2.2", 18, "task", "Structural", "Construction"),
    ("A1160", "Podium slab, basement walls and waterproofing", "2.3", 35, "task", "Structural", "Construction"),
    ("A1170", "Substructure complete", "2.3", 0, "milestone", "Structural", "Construction"),
    ("A1180", "Podium backfill and external drainage", "2.3", 15, "task", "Civil", "Construction"),
    # Superstructure
    ("A1210", "Block A concrete frame — levels 1–4", "3.1", 45, "task", "Structural", "Construction"),
    ("A1220", "Block A concrete frame — levels 5–8", "3.1", 45, "task", "Structural", "Construction"),
    ("A1230", "Block B concrete frame — levels 1–4", "3.2", 40, "task", "Structural", "Construction"),
    ("A1240", "Block B concrete frame — levels 5–8", "3.2", 40, "task", "Structural", "Construction"),
    ("A1250", "Structural steelwork — rooftop plant and canopy", "3.2", 25, "task", "Structural", "Procurement"),
    ("A1260", "Frame topped out", "3.2", 0, "milestone", "Structural", "Construction"),
    ("A1270", "Block A masonry and blockwork", "3.1", 30, "task", "Structural", "Construction"),
    ("A1280", "Block B masonry and blockwork", "3.2", 30, "task", "Structural", "Construction"),
    # Envelope
    ("A1310", "Block A facade and glazing", "4.1", 50, "task", "Facade", "Procurement"),
    ("A1320", "Block B facade and glazing", "4.1", 50, "task", "Facade", "Procurement"),
    ("A1330", "Block A roofing and rainwater goods", "4.2", 25, "task", "Facade", "Construction"),
    ("A1340", "Block B roofing and rainwater goods", "4.2", 25, "task", "Facade", "Construction"),
    ("A1350", "Rooftop plant enclosure and access", "4.2", 20, "task", "Facade", "Procurement"),
    ("A1360", "Envelope complete", "4.1", 0, "milestone", "Facade", "Construction"),
    # MEP
    ("A1410", "Mechanical risers and pipework — Block A", "5.1", 40, "task", "MEP", "Construction"),
    ("A1420", "Mechanical risers and pipework — Block B", "5.1", 40, "task", "MEP", "Construction"),
    ("A1430", "Electrical containment and risers — Block A", "5.2", 35, "task", "MEP", "Construction"),
    ("A1440", "Electrical containment and risers — Block B", "5.2", 35, "task", "MEP", "Construction"),
    ("A1450", "Air-handling and rooftop plant installation", "5.1", 30, "task", "MEP", "Procurement"),
    ("A1460", "Main switchgear and distribution", "5.2", 25, "task", "MEP", "Procurement"),
    ("A1470", "Mechanical first fix and pressure testing", "5.1", 30, "task", "MEP", "Construction"),
    ("A1480", "Electrical first fix and containment completion", "5.2", 30, "task", "MEP", "Construction"),
    ("A1490", "Above-ground drainage and water services", "5.1", 25, "task", "MEP", "Construction"),
    ("A1650", "Lift installation — Blocks A & B", "5.1", 60, "task", "MEP", "Procurement"),
    ("A1660", "Lift testing and commissioning", "5.1", 20, "task", "MEP", "Commissioning"),
    # Finishes
    ("A1510", "Block A partitions and drylining", "6.1", 35, "task", "Finishes", "Construction"),
    ("A1520", "Block B partitions and drylining", "6.1", 35, "task", "Finishes", "Construction"),
    ("A1530", "Block A screeds and wet trades", "6.1", 30, "task", "Finishes", "Construction"),
    ("A1540", "Block B screeds and wet trades", "6.1", 30, "task", "Finishes", "Construction"),
    ("A1550", "Block A painting and wall finishes", "6.1", 25, "task", "Finishes", "Construction"),
    ("A1560", "Block B painting and wall finishes", "6.1", 25, "task", "Finishes", "Construction"),
    ("A1570", "Block A joinery and doors", "6.2", 30, "task", "Finishes", "Construction"),
    ("A1580", "Block B joinery and doors", "6.2", 30, "task", "Finishes", "Construction"),
    ("A1590", "Block A flooring and tiling", "6.1", 30, "task", "Finishes", "Construction"),
    ("A1600", "Block B flooring and tiling", "6.1", 30, "task", "Finishes", "Construction"),
    ("A1610", "Block A MEP second fix and fixtures", "6.2", 35, "task", "MEP", "Construction"),
    ("A1620", "Block B MEP second fix and fixtures", "6.2", 35, "task", "MEP", "Construction"),
    ("A1630", "Block A kitchen and bathroom fit-out", "6.2", 30, "task", "Finishes", "Construction"),
    ("A1640", "Block B kitchen and bathroom fit-out", "6.2", 30, "task", "Finishes", "Construction"),
    ("A1670", "Block A decoration and snagging", "6.1", 20, "task", "Finishes", "Construction"),
    ("A1680", "Block B decoration and snagging", "6.1", 20, "task", "Finishes", "Construction"),
    ("A1690", "Blocks A & B fit-out complete", "6.2", 0, "milestone", "Finishes", "Construction"),
    # External works & handover
    ("A1710", "Landscaping and courtyard works", "7.1", 50, "task", "External", "Construction"),
    ("A1720", "External services and site drainage", "7.1", 30, "task", "External", "Construction"),
    ("A1730", "Car park and podium surfacing", "7.1", 25, "task", "External", "Construction"),
    ("A1740", "Site-wide utilities connection", "7.1", 20, "task", "External", "Construction"),
    ("A1750", "Commissioning — mechanical and electrical", "7.2", 30, "task", "MEP", "Commissioning"),
    ("A1760", "Integrated systems testing", "7.2", 15, "task", "MEP", "Commissioning"),
    ("A1770", "Client demonstrations and training", "7.2", 10, "task", "External", "Handover"),
    ("A1780", "Handover documentation and O&M manuals", "7.2", 20, "task", "External", "Handover"),
    ("A1790", "Snagging and defects close-out", "7.2", 25, "task", "External", "Handover"),
    ("A1800", "Practical completion", "7.2", 0, "milestone", "External", "Handover"),
]

# --------------------------------------------------------------------------- #
# Logic: (predecessor, successor, type, lag_days)
# --------------------------------------------------------------------------- #
RELATIONSHIP_SPECS: List[Tuple[str, str, str, int]] = [
    # Preliminaries
    ("A1010", "A1020", "FS", 0),
    ("A1010", "A1030", "SS", 2),
    ("A1020", "A1040", "FS", 0),
    ("A1030", "A1040", "FS", 0),
    # Substructure
    ("A1040", "A1110", "FS", 0),
    ("A1110", "A1120", "SS", 5),
    ("A1110", "A1130", "SS", 15),
    ("A1120", "A1130", "FS", 0),
    ("A1120", "A1140", "FS", 0),
    ("A1130", "A1150", "FS", 0),
    ("A1140", "A1160", "FS", 0),
    ("A1150", "A1160", "FS", 0),
    ("A1160", "A1170", "FS", 0),
    ("A1160", "A1180", "FS", 0),
    # Superstructure
    ("A1170", "A1210", "FS", 0),
    ("A1210", "A1220", "FS", 0),
    ("A1210", "A1230", "SS", 15),
    ("A1230", "A1240", "FS", 0),
    ("A1220", "A1250", "FS", 0),
    ("A1240", "A1250", "FS", 0),
    ("A1220", "A1260", "FS", 0),
    ("A1240", "A1260", "FS", 0),
    ("A1220", "A1270", "SS", 30),
    ("A1240", "A1280", "SS", 30),
    # Envelope
    ("A1220", "A1310", "SS", 30),
    ("A1240", "A1320", "SS", 30),
    ("A1220", "A1330", "FS", 0),
    ("A1240", "A1340", "FS", 0),
    ("A1250", "A1350", "FS", 0),
    ("A1280", "A1320", "FF", 5),
    ("A1310", "A1360", "FS", 0),
    ("A1320", "A1360", "FS", 0),
    ("A1330", "A1360", "FS", 0),
    ("A1340", "A1360", "FS", 0),
    ("A1350", "A1360", "FS", 0),
    # MEP
    ("A1220", "A1410", "SS", 35),
    ("A1240", "A1420", "SS", 35),
    ("A1220", "A1430", "SS", 35),
    ("A1240", "A1440", "SS", 35),
    ("A1350", "A1450", "FS", 0),
    ("A1440", "A1460", "FS", 0),
    ("A1410", "A1470", "FS", 0),
    ("A1420", "A1470", "FS", 0),
    ("A1430", "A1480", "FS", 0),
    ("A1440", "A1480", "FS", 0),
    ("A1420", "A1490", "FS", 0),
    ("A1240", "A1650", "SS", 20),
    ("A1650", "A1660", "FS", 0),
    ("A1460", "A1660", "FS", 0),
    # Finishes
    ("A1310", "A1510", "FS", 0),
    ("A1330", "A1510", "FS", 0),
    ("A1320", "A1520", "FS", 0),
    ("A1340", "A1520", "FS", 0),
    ("A1510", "A1530", "FS", 0),
    ("A1520", "A1540", "FS", 0),
    ("A1530", "A1550", "FS", 0),
    ("A1540", "A1560", "FS", 0),
    ("A1550", "A1570", "SS", 10),
    ("A1560", "A1580", "SS", 10),
    ("A1550", "A1590", "FS", 0),
    ("A1560", "A1600", "FS", 0),
    ("A1470", "A1610", "FS", 0),
    ("A1480", "A1610", "FS", 0),
    ("A1610", "A1620", "FS", 0),
    ("A1610", "A1630", "FS", 0),
    ("A1590", "A1630", "FS", 0),
    ("A1620", "A1640", "FS", 0),
    ("A1600", "A1640", "FS", 0),
    ("A1570", "A1670", "FS", 0),
    ("A1590", "A1670", "FS", 0),
    ("A1630", "A1670", "FS", 0),
    ("A1580", "A1680", "FS", 0),
    ("A1600", "A1680", "FS", 0),
    ("A1640", "A1680", "FS", 0),
    ("A1670", "A1690", "FS", 0),
    ("A1680", "A1690", "FS", 0),
    # External works & handover
    ("A1180", "A1720", "FS", 0),
    ("A1720", "A1730", "FS", 0),
    ("A1360", "A1710", "FS", 0),
    ("A1460", "A1740", "FS", 0),
    ("A1470", "A1750", "FS", 0),
    ("A1480", "A1750", "FS", 0),
    ("A1490", "A1750", "FS", 0),
    ("A1740", "A1750", "FS", 0),
    ("A1750", "A1760", "FS", 0),
    ("A1660", "A1760", "FS", 0),
    ("A1760", "A1770", "FS", 0),
    ("A1760", "A1780", "FS", 0),
    ("A1670", "A1790", "FS", 0),
    ("A1680", "A1790", "FS", 0),
    ("A1770", "A1790", "FS", 0),
    ("A1780", "A1790", "FS", 0),
    ("A1790", "A1800", "FS", 0),
    ("A1760", "A1800", "FS", 0),
    ("A1710", "A1800", "FS", 0),
]

SIX_DAY_CODES = {"A1210", "A1220", "A1230", "A1240"}

# --------------------------------------------------------------------------- #
# Resources and assignments
# --------------------------------------------------------------------------- #
RESOURCE_SPECS = [
    # code, name, type, unit, standard_rate, max_units_per_day, notes
    ("LAB-01", "Site operatives", "labour", "hours", 42.0, 60.0, "General site labour and labourers"),
    ("LAB-02", "Steel fixers", "labour", "hours", 55.0, 24.0, "Concrete frame reinforcement crews"),
    ("LAB-03", "Electricians", "labour", "hours", 62.0, 16.0, "Electrical containment and first fix"),
    ("LAB-04", "Mechanical fitters", "labour", "hours", 60.0, 14.0, "Mechanical pipework and plant fitters"),
    ("EQ-01", "Tower crane", "equipment", "days", 1800.0, 1.0, "Luffing jib tower crane on hire"),
    ("EQ-02", "Concrete pump", "equipment", "days", 950.0, 1.0, "Truck-mounted concrete pump"),
    ("MAT-01", "Structural steel sections", "material", "tonnes", 2850.0, 12.0, "Fabricated steel sections"),
    ("MAT-02", "Glazing units", "material", "m2", 410.0, 40.0, "Unitised facade glazing panels"),
]

ASSIGNMENT_SPECS: List[Tuple[str, str, float]] = [
    ("A1010", "LAB-01", 8),
    ("A1020", "LAB-01", 6),
    ("A1120", "LAB-02", 12),
    ("A1130", "LAB-02", 12),
    ("A1140", "LAB-02", 12),
    ("A1140", "EQ-02", 1),
    ("A1150", "LAB-02", 12),
    ("A1150", "EQ-02", 1),
    ("A1210", "LAB-02", 12),
    ("A1210", "EQ-01", 1),
    ("A1220", "LAB-02", 12),
    ("A1220", "EQ-01", 1),
    ("A1230", "LAB-02", 12),
    ("A1230", "EQ-01", 1),
    ("A1240", "LAB-02", 12),
    ("A1240", "EQ-01", 1),
    ("A1250", "MAT-01", 6),
    ("A1310", "MAT-02", 30),
    ("A1320", "MAT-02", 30),
    ("A1410", "LAB-04", 6),
    ("A1420", "LAB-04", 6),
    ("A1430", "LAB-03", 6),
    ("A1440", "LAB-03", 6),
    ("A1450", "LAB-04", 6),
    ("A1460", "LAB-03", 6),
    ("A1470", "LAB-04", 6),
    ("A1480", "LAB-03", 6),
    ("A1510", "LAB-01", 8),
    ("A1520", "LAB-01", 8),
    ("A1530", "LAB-01", 8),
    ("A1540", "LAB-01", 8),
    ("A1610", "LAB-03", 4),
    ("A1610", "LAB-04", 4),
    ("A1620", "LAB-03", 4),
    ("A1620", "LAB-04", 4),
    ("A1710", "LAB-01", 8),
    ("A1720", "LAB-01", 6),
    ("A1730", "LAB-01", 6),
]

# --------------------------------------------------------------------------- #
# Cost allocations: BOQ item code -> [(activity code, amount, cost_type, description)]
# Amounts sum exactly to each approved BOQ line amount for RIV-001.
# --------------------------------------------------------------------------- #
COST_ALLOCATION_SPECS: Dict[str, List[Tuple[str, float, str, str]]] = {
    "01.10": [
        ("A1010", 120000, "subcontract", "Site establishment, hoarding and signage"),
        ("A1020", 40000, "equipment", "Temporary services, welfare and logistics"),
        ("A1030", 25000, "labour", "Inductions, PPE and safety training"),
    ],
    "02.10": [
        ("A1110", 201600, "subcontract", "Bulk excavation, cart away and disposal"),
    ],
    "03.10": [
        ("A1120", 100000, "material", "Piling and reinforced concrete to Block A"),
        ("A1130", 90000, "material", "Piling and reinforced concrete to Block B"),
        ("A1140", 90000, "material", "Pile caps and ground beams — Block A"),
        ("A1150", 76250, "material", "Pile caps and ground beams — Block B"),
    ],
    "03.20": [
        ("A1210", 185000, "material", "Concrete frame — Block A levels 1–4"),
        ("A1220", 185000, "material", "Concrete frame — Block A levels 5–8"),
        ("A1230", 172000, "material", "Concrete frame — Block B levels 1–4"),
        ("A1240", 172000, "material", "Concrete frame — Block B levels 5–8"),
    ],
    "04.10": [
        ("A1250", 812000, "material", "Structural steelwork — rooftop plant and canopy"),
        ("A1350", 100000, "material", "Rooftop plant enclosure steelwork"),
    ],
    "05.10": [
        ("A1310", 861000, "subcontract", "Block A unitised facade and glazing"),
        ("A1320", 861000, "subcontract", "Block B unitised facade and glazing"),
    ],
    "06.10": [
        ("A1410", 280000, "labour", "Mechanical risers and pipework — Block A"),
        ("A1420", 280000, "labour", "Mechanical risers and pipework — Block B"),
        ("A1450", 350000, "equipment", "Air-handling and rooftop plant"),
        ("A1470", 220000, "labour", "Mechanical first fix and pressure testing"),
        ("A1490", 80000, "material", "Above-ground drainage and water services"),
        ("A1610", 80000, "labour", "Mechanical second fix — Block A"),
        ("A1620", 80000, "labour", "Mechanical second fix — Block B"),
        ("A1650", 80000, "equipment", "Lift installation"),
    ],
    "06.20": [
        ("A1430", 230000, "labour", "Electrical containment and risers — Block A"),
        ("A1440", 230000, "labour", "Electrical containment and risers — Block B"),
        ("A1460", 210000, "equipment", "Main switchgear and distribution"),
        ("A1480", 190000, "labour", "Electrical first fix and containment completion"),
        ("A1740", 60000, "subcontract", "Site-wide utilities connection"),
        ("A1660", 30000, "labour", "Lift testing and commissioning"),
        ("A1750", 30000, "labour", "Electrical commissioning support"),
    ],
    "07.10": [
        ("A1510", 85000, "labour", "Block A partitions and drylining"),
        ("A1520", 85000, "labour", "Block B partitions and drylining"),
        ("A1530", 85000, "labour", "Block A screeds and wet trades"),
        ("A1540", 85000, "labour", "Block B screeds and wet trades"),
        ("A1550", 85000, "labour", "Block A painting and wall finishes"),
        ("A1560", 85000, "labour", "Block B painting and wall finishes"),
        ("A1570", 85000, "labour", "Block A joinery and doors"),
        ("A1580", 85000, "labour", "Block B joinery and doors"),
        ("A1590", 85000, "labour", "Block A flooring and tiling"),
        ("A1600", 85000, "labour", "Block B flooring and tiling"),
    ],
    "08.10": [
        ("A1710", 240000, "subcontract", "Landscaping and courtyard works"),
        ("A1720", 90000, "subcontract", "External services and site drainage"),
        ("A1730", 90000, "subcontract", "Car park and podium surfacing"),
    ],
}

# Existing approved/paid demo expenses linked to BOQ lines for mapped actual cost.
EXPENSE_LINKS = {
    "Site security services": "01.10",
    "Excavation plant hire": "02.10",
    "Glazing package deposit": "05.10",
    "Waste removal and skips": "02.10",
    "Mechanical first fix progress claim": "06.10",
    "Site power and utilities": "01.10",
    "Structural steel delivery": "04.10",
    "Tower crane hire — month 4": "01.10",
    "Groundworks subcontractor valuation 3": "02.10",
    "Concrete supply — Level 2 slab": "03.20",
}

# Progress overrides for a realistic, slightly-behind position at the data date.
COMPLETED_FINISH_DELAYS = {"A1130": 4, "A1240": 5, "A1420": 3}
IN_PROGRESS_OVERRIDES = {
    "A1320": {"pct": 70, "remaining": 16},
    "A1350": {"pct": 45, "remaining": 12},
    "A1460": {"pct": 35, "remaining": 18},
    "A1470": {"pct": 20, "remaining": 24},
    "A1480": {"pct": 40, "remaining": 20},
    "A1490": {"pct": 25, "remaining": 20},
    "A1510": {"pct": 35, "remaining": 24},
    "A1650": {"pct": 65, "remaining": 20},
}


def _clear_planning(db: Session, company_id: str, project_id: str) -> None:
    """Remove existing planning data for a project (children first)."""
    act_ids = select(PlanActivity.id).where(PlanActivity.project_id == project_id)
    type_ids = select(PlanActivityCodeType.id).where(PlanActivityCodeType.project_id == project_id)
    baseline_ids = select(PlanBaseline.id).where(PlanBaseline.project_id == project_id)
    update_ids = select(PlanProgressUpdate.id).where(PlanProgressUpdate.project_id == project_id)
    event_ids = select(PlanDelayEvent.id).where(PlanDelayEvent.project_id == project_id)

    db.execute(delete(PlanProgressEntry).where(PlanProgressEntry.update_id.in_(update_ids)))
    db.execute(delete(PlanDelayEventActivity).where(PlanDelayEventActivity.delay_event_id.in_(event_ids)))
    db.execute(delete(PlanBaselineActivity).where(PlanBaselineActivity.baseline_id.in_(baseline_ids)))
    db.execute(delete(PlanBaselineRelationship).where(PlanBaselineRelationship.baseline_id.in_(baseline_ids)))
    db.execute(delete(PlanActivityCodeAssignment).where(PlanActivityCodeAssignment.activity_id.in_(act_ids)))
    db.execute(delete(PlanActivityCodeValue).where(PlanActivityCodeValue.code_type_id.in_(type_ids)))
    # Remove only the seed's own valuation top-ups so repeated --force runs stay idempotent.
    db.execute(
        delete(Expense).where(
            Expense.project_id == project_id,
            Expense.reference.like("VAL-RIV-%"),
            Expense.description.like("Interim valuation %"),
        )
    )
    for model in (
        PlanProgressUpdate,
        PlanEvmSnapshot,
        PlanCostAllocation,
        PlanResourceAssignment,
        PlanResource,
        PlanDelayEvent,
        PlanScenario,
        PlanBaseline,
        PlanActivityCodeType,
        PlanRelationship,
        PlanActivity,
        PlanScheduleRun,
        PlanProjectSettings,
    ):
        db.execute(delete(model).where(model.project_id == project_id))
    db.execute(
        update(PlanWbsNode)
        .where(PlanWbsNode.project_id == project_id)
        .values(parent_id=None)
    )
    db.execute(delete(PlanWbsNode).where(PlanWbsNode.project_id == project_id))
    cal_ids = db.scalars(
        select(PlanCalendar.id).where(PlanCalendar.project_id == project_id)
    ).all()
    if cal_ids:
        db.execute(delete(PlanCalendarException).where(PlanCalendarException.calendar_id.in_(cal_ids)))
        db.execute(delete(PlanCalendar).where(PlanCalendar.id.in_(cal_ids)))
    db.flush()


def _seed_calendars_and_settings(
    db: Session, company_id: str, project: Project, data_date: date
) -> Tuple[PlanProjectSettings, PlanCalendar, PlanCalendar]:
    settings, _ = ensure_setup(db, company_id, project)
    default_cal = db.get(PlanCalendar, settings.default_calendar_id)
    if default_cal is None:
        default_cal = db.scalars(
            select(PlanCalendar).where(PlanCalendar.project_id == project.id)
        ).first()
    default_cal.name = "Standard 5-day week"
    default_cal.description = "Monday to Friday, 8 hours per day, with public holidays."
    default_cal.workweek = [0, 1, 2, 3, 4]
    default_cal.hours_per_day = 8.0
    default_cal.is_default = True
    # Public holidays as non-working exceptions.
    existing = {
        row.exception_date
        for row in db.scalars(
            select(PlanCalendarException).where(PlanCalendarException.calendar_id == default_cal.id)
        ).all()
    }
    holidays = [
        (date(2026, 1, 1), "New Year's Day"),
        (date(2026, 7, 3), "Independence Day (observed)"),
        (date(2026, 11, 26), "Thanksgiving"),
        (date(2026, 12, 25), "Christmas Day"),
        (date(2027, 1, 1), "New Year's Day"),
        (date(2027, 5, 31), "Memorial Day"),
        (date(2027, 7, 5), "Independence Day (observed)"),
    ]
    for holiday_date, label in holidays:
        if holiday_date not in existing:
            db.add(
                PlanCalendarException(
                    company_id=company_id,
                    calendar_id=default_cal.id,
                    exception_date=holiday_date,
                    name=label,
                    is_working=False,
                )
            )
    six_day = PlanCalendar(
        company_id=company_id,
        project_id=project.id,
        name="6-day structural week",
        description="Monday to Saturday, 8 hours per day for concrete frame works.",
        workweek=[0, 1, 2, 3, 4, 5],
        hours_per_day=8.0,
        is_default=False,
    )
    db.add(six_day)
    db.flush()
    settings.schedule_start = date(2026, 1, 5)
    settings.data_date = data_date
    settings.must_finish_date = project.end_date or date(2027, 12, 28)
    settings.default_calendar_id = default_cal.id
    settings.critical_float_threshold = 0
    settings.near_critical_days = 5
    db.flush()
    return settings, default_cal, six_day


def _seed_wbs_codes_activities(
    db: Session,
    company_id: str,
    project: Project,
    six_day: PlanCalendar,
    owner_id: Optional[str],
) -> Tuple[Dict[str, PlanWbsNode], Dict[str, PlanActivity]]:
    wbs_by_code: Dict[str, PlanWbsNode] = {}
    for index, (code, parent_code, name, description) in enumerate(WBS_SPECS, 1):
        node = PlanWbsNode(
            company_id=company_id,
            project_id=project.id,
            parent_id=wbs_by_code[parent_code].id if parent_code else None,
            code=code,
            name=name,
            description=description,
            sort_order=index,
        )
        db.add(node)
        db.flush()
        wbs_by_code[code] = node

    # Activity code types and values.
    value_by_key: Dict[Tuple[str, str], PlanActivityCodeValue] = {}
    for type_name, values in CODE_TYPES.items():
        code_type = PlanActivityCodeType(
            company_id=company_id,
            project_id=project.id,
            name=type_name,
            description=f"Activity {type_name.lower()} classification",
        )
        db.add(code_type)
        db.flush()
        for order, (value, description, color) in enumerate(values, 1):
            row = PlanActivityCodeValue(
                company_id=company_id,
                code_type_id=code_type.id,
                value=value,
                description=description,
                color=color,
                sort_order=order,
            )
            db.add(row)
            db.flush()
            value_by_key[(type_name, value)] = row

    activities_by_code: Dict[str, PlanActivity] = {}
    for index, (code, name, wbs_code, duration, act_type, discipline, stage) in enumerate(
        ACTIVITY_SPECS, 1
    ):
        act = PlanActivity(
            company_id=company_id,
            project_id=project.id,
            wbs_id=wbs_by_code[wbs_code].id,
            calendar_id=six_day.id if code in SIX_DAY_CODES else None,
            code=code,
            name=name,
            description="",
            activity_type=act_type,
            duration_days=0 if act_type == "milestone" else int(duration),
            status="not_started",
            priority=10,
            percent_complete=0.0,
            budgeted_cost=Decimal("0"),
            actual_cost=Decimal("0"),
            sort_order=index,
            created_by=owner_id,
        )
        db.add(act)
        db.flush()
        activities_by_code[code] = act
        for type_name, value in (("Discipline", discipline), ("Stage", stage)):
            cv = value_by_key.get((type_name, value))
            if cv is not None:
                db.add(
                    PlanActivityCodeAssignment(
                        company_id=company_id,
                        activity_id=act.id,
                        code_value_id=cv.id,
                    )
                )
    db.flush()

    for pred_code, succ_code, rel_type, lag_days in RELATIONSHIP_SPECS:
        pred = activities_by_code[pred_code]
        succ = activities_by_code[succ_code]
        db.add(
            PlanRelationship(
                company_id=company_id,
                project_id=project.id,
                predecessor_id=pred.id,
                successor_id=succ.id,
                rel_type=rel_type,
                lag_days=lag_days,
            )
        )
    db.flush()
    return wbs_by_code, activities_by_code


def _seed_resources_costs(
    db: Session,
    company_id: str,
    project: Project,
    activities_by_code: Dict[str, PlanActivity],
    default_cal: PlanCalendar,
    owner_id: Optional[str],
    data_date: date,
) -> Dict[str, PlanResource]:
    resources: Dict[str, PlanResource] = {}
    for code, name, rtype, unit, rate, max_units, notes in RESOURCE_SPECS:
        row = PlanResource(
            company_id=company_id,
            project_id=project.id,
            code=code,
            name=name,
            resource_type=rtype,
            unit=unit,
            standard_rate=Decimal(str(rate)),
            max_units_per_day=max_units,
            calendar_id=default_cal.id if rtype == "equipment" else None,
            notes=notes,
            is_active=True,
        )
        db.add(row)
        db.flush()
        resources[code] = row

    for act_code, res_code, units in ASSIGNMENT_SPECS:
        act = activities_by_code.get(act_code)
        res = resources.get(res_code)
        if not act or not res:
            continue
        db.add(
            PlanResourceAssignment(
                company_id=company_id,
                project_id=project.id,
                activity_id=act.id,
                resource_id=res.id,
                units_per_day=units,
                notes="",
            )
        )

    budget = db.scalars(
        select(Budget)
        .where(Budget.company_id == company_id, Budget.project_id == project.id)
        .order_by(Budget.created_at.desc())
    ).first()
    budget_items: Dict[str, BudgetItem] = {}
    if budget:
        for item in db.scalars(
            select(BudgetItem).where(
                BudgetItem.company_id == company_id, BudgetItem.budget_id == budget.id
            )
        ).all():
            budget_items[item.code] = item

    # Cost allocations per BOQ line, resolved by activity code.
    for item_code, allocations in COST_ALLOCATION_SPECS.items():
        item = budget_items.get(item_code)
        if item is None:
            continue
        for act_code, amount, cost_type, description in allocations:
            act = activities_by_code.get(act_code)
            if act is None:
                continue
            db.add(
                PlanCostAllocation(
                    company_id=company_id,
                    project_id=project.id,
                    activity_id=act.id,
                    budget_item_id=item.id,
                    cost_type=cost_type,
                    description=description,
                    amount=Decimal(str(amount)),
                )
            )
    db.flush()

    # Link existing approved/paid RIV expenses to BOQ lines for mapped actuals.
    expenses = db.scalars(
        select(Expense).where(
            Expense.company_id == company_id, Expense.project_id == project.id
        )
    ).all()
    for expense in expenses:
        item_code = EXPENSE_LINKS.get(expense.description)
        if not item_code:
            continue
        item = budget_items.get(item_code)
        if item is not None:
            expense.budget_item_id = item.id
    db.flush()
    # Sync each activity's budgeted/actual cost from the allocations before the
    # primary baseline is captured so the baseline carries the loaded budget.
    controls.cost_loading(db, company_id, project)
    db.flush()
    return resources


def _seed_actual_cost_topup(
    db: Session,
    company_id: str,
    project: Project,
    budget_items: Dict[str, BudgetItem],
    data_date: date,
    owner_id: Optional[str],
) -> None:
    """Top up approved actuals so AC sits ~5% above EV at the data date."""
    evm_now = controls.evm_data(db, company_id, project, include_series=False)
    current_ac = Decimal(str(evm_now["ac"] or 0))
    earned = Decimal(str(evm_now["ev"] or 0))
    target_ac = (earned * Decimal("1.05")).quantize(Decimal("0.01"))
    top_up = target_ac - current_ac
    if top_up <= 0:
        return
    major_items = [
        budget_items[code]
        for code in ("03.20", "04.10", "05.10", "06.10", "06.20", "07.10")
        if code in budget_items
    ]
    slices = 8
    chunk = (top_up / slices).quantize(Decimal("0.01"))
    for i in range(slices):
        amount = chunk if i < slices - 1 else top_up - chunk * (slices - 1)
        exp_date = data_date - timedelta(days=2 * (slices - i))
        item = major_items[i % len(major_items)]
        stamp = datetime(exp_date.year, exp_date.month, exp_date.day, 12, 0, tzinfo=timezone.utc)
        db.add(
            Expense(
                company_id=company_id,
                project_id=project.id,
                budget_item_id=item.id,
                supplier_id=None,
                description=f"Interim valuation {i + 1} — {item.description}",
                category="Subcontractors",
                amount=amount,
                expense_date=exp_date,
                status="approved",
                reference=f"VAL-RIV-{i + 1:02d}",
                created_by=owner_id,
                approved_at=stamp,
            )
        )
    db.flush()


def _build_progress_entries(
    db: Session,
    company_id: str,
    project: Project,
    data_date: date,
    activities: List[PlanActivity],
    result,
    default_cal,
) -> List[PlanProgressEntry]:
    entries: List[PlanProgressEntry] = []
    for act in activities:
        res = result.activities.get(act.id, {})
        early_start = res.get("early_start") or act.early_start
        early_finish = res.get("early_finish") or act.early_finish
        if not early_start or not early_finish:
            continue
        if early_finish <= data_date:
            delay = int(COMPLETED_FINISH_DELAYS.get(act.code, 0))
            actual_start = early_start
            actual_finish = early_finish + timedelta(days=delay)
            entries.append(
                PlanProgressEntry(
                    company_id=company_id,
                    activity_id=act.id,
                    percent_complete=100.0,
                    actual_start=actual_start,
                    actual_finish=actual_finish,
                    remaining_duration=0,
                    notes="Completed and accepted on site" if not delay else "Completed with reported delay",
                )
            )
        elif early_start <= data_date < early_finish:
            override = IN_PROGRESS_OVERRIDES.get(act.code)
            if override:
                pct = float(override["pct"])
                remaining = int(override["remaining"])
                note = "Reported behind planned progress"
            else:
                span = max(1, (early_finish - early_start).days)
                elapsed = max(0, (data_date - early_start).days)
                ratio = min(0.9, max(0.1, elapsed / span))
                if act.activity_type == "milestone":
                    pct = 0.0
                    remaining = 0
                else:
                    pct = round(ratio * 100)
                    remaining = max(1, int(round(act.duration_days * (1 - pct / 100.0))))
                note = ""
            entries.append(
                PlanProgressEntry(
                    company_id=company_id,
                    activity_id=act.id,
                    percent_complete=pct,
                    actual_start=early_start,
                    actual_finish=None,
                    remaining_duration=remaining,
                    notes=note,
                )
            )
    return entries


def _seed_progress(
    db: Session,
    company_id: str,
    project: Project,
    data_date: date,
    settings: PlanProjectSettings,
    activities_by_code: Dict[str, PlanActivity],
    activities: List[PlanActivity],
    baseline_result,
    default_cal,
    owner_id: Optional[str],
) -> None:
    now = utcnow()
    approved = PlanProgressUpdate(
        company_id=company_id,
        project_id=project.id,
        period_type="weekly",
        period_date=data_date,
        title="Week 50 site progress",
        notes="Weekly site walk with the construction manager and package engineers.",
        status="draft",
        created_by=owner_id,
    )
    db.add(approved)
    db.flush()
    entries = _build_progress_entries(
        db, company_id, project, data_date, activities, baseline_result, default_cal
    )
    for entry in entries:
        entry.update_id = approved.id
        db.add(entry)
    db.flush()
    controls.apply_progress_update(db, approved)
    approved.submitted_by = owner_id
    approved.submitted_at = now
    approved.reviewed_by = owner_id
    approved.reviewed_at = now
    approved.review_comment = "Verified against the site diary and survey records."
    db.flush()
    result, settings, _run = schedule_project(
        db, company_id, project.id, trigger="progress_approved", user_id=owner_id
    )

    # Submitted update for next week (awaiting review; not applied).
    pending_period = data_date + timedelta(days=7)
    pending = PlanProgressUpdate(
        company_id=company_id,
        project_id=project.id,
        period_type="weekly",
        period_date=pending_period,
        title="Week 51 site progress — submitted for review",
        notes="Submitted by the site team. Includes updated fit-out percentages.",
        status="submitted",
        submitted_by=owner_id,
        submitted_at=now,
        created_by=owner_id,
    )
    db.add(pending)
    db.flush()
    for act_code, pct, remaining in (
        ("A1320", 82, 9),
        ("A1460", 50, 12),
        ("A1510", 50, 18),
        ("A1480", 55, 12),
    ):
        act = activities_by_code.get(act_code)
        if act is None:
            continue
        db.add(
            PlanProgressEntry(
                company_id=company_id,
                update_id=pending.id,
                activity_id=act.id,
                percent_complete=float(pct),
                actual_start=act.actual_start or act.early_start,
                actual_finish=None,
                remaining_duration=remaining,
                notes="Awaiting site verification",
            )
        )

    # Rejected update from two weeks ago (locked after rejection, never applied).
    rejected_period = data_date - timedelta(days=14)
    rejected = PlanProgressUpdate(
        company_id=company_id,
        project_id=project.id,
        period_type="weekly",
        period_date=rejected_period,
        title="Week 48 site progress",
        notes="Initial progress return — returned for correction.",
        status="rejected",
        submitted_by=owner_id,
        submitted_at=now,
        reviewed_by=owner_id,
        reviewed_at=now,
        review_comment="Actual start dates do not match the daily site diary — please correct and resubmit.",
        created_by=owner_id,
    )
    db.add(rejected)
    db.flush()
    for act_code, pct in (("A1320", 90), ("A1350", 80), ("A1510", 15)):
        act = activities_by_code.get(act_code)
        if act is None:
            continue
        db.add(
            PlanProgressEntry(
                company_id=company_id,
                update_id=rejected.id,
                activity_id=act.id,
                percent_complete=float(pct),
                actual_start=act.early_start,
                actual_finish=None,
                remaining_duration=5,
                notes="",
            )
        )
    db.flush()
    return result


def _seed_baselines(
    db: Session, company_id: str, project: Project, owner_id: Optional[str]
) -> PlanBaseline:
    primary = controls.create_baseline(
        db,
        company_id,
        project.id,
        "Contract Baseline Rev A",
        "Approved contract programme at award. Captured before site progress was applied.",
        owner_id,
    )
    primary.status = "approved"
    primary.is_primary = True
    primary.approved_by = owner_id
    primary.approved_at = utcnow()
    primary.rejection_reason = ""
    db.flush()
    return primary


def _seed_reforecast_baseline(
    db: Session, company_id: str, project: Project, owner_id: Optional[str]
) -> PlanBaseline:
    draft = controls.create_baseline(
        db,
        company_id,
        project.id,
        "Interim Reforecast Rev B (draft)",
        "Working reforecast reflecting reported progress and facade slippage. Not yet approved.",
        owner_id,
    )
    db.flush()
    return draft


def _seed_delay_events(
    db: Session,
    company_id: str,
    project: Project,
    data_date: date,
    activities_by_code: Dict[str, PlanActivity],
    activities: List[PlanActivity],
    owner_id: Optional[str],
) -> None:
    # Pick in-progress / future critical activities from the live programme.
    active_critical = [
        act
        for act in activities
        if act.status in ("in_progress", "not_started")
        and act.activity_type == "task"
        and act.is_critical
        and act.early_finish
        and act.early_finish >= data_date
    ]
    active_critical.sort(key=lambda a: (a.early_start or date.max, a.code))
    preferred = [a for a in active_critical if a.code in ("A1510", "A1320", "A1460", "A1350", "A1470")]
    primary_target = (preferred or active_critical or [
        a for a in activities if a.status != "completed" and a.activity_type == "task"
    ])[0]
    secondary_pool = [a for a in active_critical if a.id != primary_target.id] or [
        a for a in activities if a.status != "completed" and a.id != primary_target.id
    ]
    secondary_target = secondary_pool[0] if secondary_pool else None

    event1 = PlanDelayEvent(
        company_id=company_id,
        project_id=project.id,
        ref_number="DE-001",
        title="Late release of revised facade design",
        description=(
            "Employer's architect issued a revised facade interface drawing after the "
            "coordinated design freeze, delaying facade and partition works."
        ),
        event_date=data_date - timedelta(days=21),
        start_date=data_date - timedelta(days=21),
        end_date=data_date - timedelta(days=14),
        event_type="design",
        responsible_party="employer",
        status="assessed",
        days_claimed=6,
        eot_requested=6,
        eot_granted=0,
        eot_status="requested",
        cost_impact=Decimal("32000"),
        created_by=owner_id,
    )
    event2 = PlanDelayEvent(
        company_id=company_id,
        project_id=project.id,
        ref_number="DE-002",
        title="Exceptional rainfall and standing water",
        description="Record rainfall over five consecutive days prevented external works and deliveries.",
        event_date=data_date - timedelta(days=9),
        start_date=data_date - timedelta(days=9),
        end_date=data_date - timedelta(days=5),
        event_type="weather",
        responsible_party="neutral",
        status="notified",
        days_claimed=4,
        eot_requested=4,
        eot_granted=0,
        eot_status="requested",
        cost_impact=Decimal("12500"),
        created_by=owner_id,
    )
    event3 = PlanDelayEvent(
        company_id=company_id,
        project_id=project.id,
        ref_number="DE-003",
        title="Contractor plant breakdown during Block B frame",
        description="Concrete pump breakdown delayed one pour cycle. Contractor risk — no EOT claimed.",
        event_date=data_date - timedelta(days=101),
        start_date=data_date - timedelta(days=101),
        end_date=data_date - timedelta(days=100),
        event_type="contractor",
        responsible_party="contractor",
        status="closed",
        days_claimed=0,
        eot_requested=0,
        eot_granted=0,
        eot_status="none",
        cost_impact=Decimal("18000"),
        created_by=owner_id,
    )
    db.add_all([event1, event2, event3])
    db.flush()

    db.add_all(
        [
            PlanDelayEventActivity(
                company_id=company_id,
                delay_event_id=event1.id,
                activity_id=primary_target.id,
                delay_days=6,
                notes="Delay inserted into remaining critical work",
            ),
            PlanDelayEventActivity(
                company_id=company_id,
                delay_event_id=event2.id,
                activity_id=(secondary_target or primary_target).id,
                delay_days=4,
                notes="Potential impact — awaiting substantiation",
            ),
            PlanDelayEventActivity(
                company_id=company_id,
                delay_event_id=event3.id,
                activity_id=activities_by_code["A1240"].id,
                delay_days=0,
                notes="Completed activity — absorbed by sequence",
            ),
        ]
    )
    db.flush()
    analysis.run_tia(db, company_id, project, event1)
    db.flush()


def _seed_scenarios(
    db: Session,
    company_id: str,
    project: Project,
    activities_by_code: Dict[str, PlanActivity],
    owner_id: Optional[str],
) -> None:
    def _activity_adjustments(codes: List[str], delta: int) -> list:
        out = []
        for code in codes:
            act = activities_by_code.get(code)
            if act is not None:
                out.append({"kind": "activity", "activity_id": act.id, "duration_delta": delta})
        return out

    what_if = PlanScenario(
        company_id=company_id,
        project_id=project.id,
        name="Accelerate fit-out with a second shift",
        description=(
            "Add a second shift to partitions, screeds, joinery and flooring to recover "
            "time lost on the Block B facade."
        ),
        scenario_type="what_if",
        base_type="current",
        status="draft",
        adjustments=_activity_adjustments(
            ["A1510", "A1520", "A1530", "A1540", "A1570", "A1580", "A1590", "A1600"], -4
        ),
        created_by=owner_id,
    )
    recovery = PlanScenario(
        company_id=company_id,
        project_id=project.id,
        name="Recovery programme — resequence MEP and fit-out",
        description=(
            "Compress MEP first fix and fit-out durations by resequencing trades and "
            "prefabricating risers. Test whether the forecast completion returns to baseline."
        ),
        scenario_type="recovery",
        base_type="current",
        status="draft",
        adjustments=_activity_adjustments(
            ["A1450", "A1460", "A1470", "A1480", "A1510", "A1520", "A1590", "A1600"], -5
        ),
        created_by=owner_id,
    )
    db.add_all([what_if, recovery])
    db.flush()
    analysis.run_scenario(db, company_id, project, what_if)
    analysis.run_scenario(db, company_id, project, recovery)
    db.flush()


def _seed_evm_snapshots(
    db: Session, company_id: str, project: Project, data_date: date, owner_id: Optional[str]
) -> None:
    for label, as_of, notes in (
        ("Month 11 position", data_date - timedelta(days=28), "Month 11 forecast position (demo seed)"),
        ("Week 50 position", data_date, "Week 50 position at the current data date (demo seed)"),
    ):
        data = controls.evm_data(db, company_id, project, as_of=as_of, include_series=False)
        db.add(
            PlanEvmSnapshot(
                company_id=company_id,
                project_id=project.id,
                snapshot_date=as_of,
                data_date=data["data_date"],
                bac=Decimal(str(data["bac"])),
                pv=Decimal(str(data["pv"])),
                ev=Decimal(str(data["ev"])),
                ac=Decimal(str(data["ac"])),
                sv=Decimal(str(data["sv"])),
                cv=Decimal(str(data["cv"])),
                spi=data["spi"],
                cpi=data["cpi"],
                eac=Decimal(str(data["eac"])),
                etc=Decimal(str(data["etc"])),
                vac=Decimal(str(data["vac"])),
                tcpi=data["tcpi"],
                notes=notes,
                created_by=owner_id,
            )
        )
        db.flush()


def _seed_riverside(
    db: Session, company: Company, project: Project, owner_id: Optional[str], data_date: date
) -> dict:
    company_id = company.id
    settings, default_cal, six_day = _seed_calendars_and_settings(db, company_id, project, data_date)
    wbs_by_code, activities_by_code = _seed_wbs_codes_activities(
        db, company_id, project, six_day, owner_id
    )

    # Initial baseline schedule (before progress) and baseline snapshots.
    initial_result, settings, _run = schedule_project(
        db, company_id, project.id, trigger="manual", user_id=owner_id
    )
    _seed_resources_costs(
        db, company_id, project, activities_by_code, default_cal, owner_id, data_date
    )
    db.flush()
    primary = _seed_baselines(db, company_id, project, owner_id)

    activities = db.scalars(
        select(PlanActivity)
        .where(PlanActivity.company_id == company_id, PlanActivity.project_id == project.id)
        .order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())
    ).all()

    live_result = _seed_progress(
        db,
        company_id,
        project,
        data_date,
        settings,
        activities_by_code,
        activities,
        initial_result,
        default_cal,
        owner_id,
    )
    # Top up actuals once progress (and therefore earned value) is established.
    budget = db.scalars(
        select(Budget)
        .where(Budget.company_id == company_id, Budget.project_id == project.id)
        .order_by(Budget.created_at.desc())
    ).first()
    budget_items = (
        {
            item.code: item
            for item in db.scalars(
                select(BudgetItem).where(
                    BudgetItem.company_id == company_id, BudgetItem.budget_id == budget.id
                )
            ).all()
        }
        if budget
        else {}
    )
    _seed_actual_cost_topup(db, company_id, project, budget_items, data_date, owner_id)
    _seed_reforecast_baseline(db, company_id, project, owner_id)

    _seed_delay_events(
        db, company_id, project, data_date, activities_by_code, activities, owner_id
    )
    _seed_scenarios(db, company_id, project, activities_by_code, owner_id)
    _seed_evm_snapshots(db, company_id, project, data_date, owner_id)

    evm = controls.evm_data(db, company_id, project, include_series=False)
    return {
        "project": project.code,
        "activities": len(activities),
        "relationships": len(RELATIONSHIP_SPECS),
        "wbs_nodes": len(WBS_SPECS),
        "resources": len(RESOURCE_SPECS),
        "assignments": len(ASSIGNMENT_SPECS),
        "cost_allocations": sum(len(v) for v in COST_ALLOCATION_SPECS.values()),
        "baseline_finish": str(primary.project_finish),
        "live_finish": str(live_result.project_finish),
        "critical_count": live_result.critical_count,
        "evm": {
            "bac": evm["bac"],
            "pv": evm["pv"],
            "ev": evm["ev"],
            "ac": evm["ac"],
            "spi": evm["spi"],
            "cpi": evm["cpi"],
        },
    }


def seed_planning_demo(force: bool = False) -> dict:
    init_db()
    db = SessionLocal()
    try:
        company = db.scalars(select(Company).where(Company.slug == DEMO_SLUG)).first()
        if company is None:
            raise RuntimeError(
                "Demo company not found. Run backend.app.seed first (or enable SEED_DEMO_DATA)."
            )
        owner_membership = db.scalars(
            select(Membership)
            .where(Membership.company_id == company.id, Membership.role == "owner")
        ).first()
        owner_id = owner_membership.user_id if owner_membership else None
        project = db.scalars(
            select(Project).where(
                Project.company_id == company.id, Project.code == TARGET_PROJECT
            )
        ).first()
        if project is None:
            raise RuntimeError(f"Demo project {TARGET_PROJECT} not found")

        existing = db.scalar(
            select(func.count(PlanActivity.id)).where(PlanActivity.project_id == project.id)
        )
        if existing and not force:
            return {
                "created": False,
                "skipped": True,
                "message": f"{project.code} already has {existing} planning activities. Use --force to replace.",
            }
        if existing and force:
            _clear_planning(db, company.id, project.id)
            db.flush()
        data_date = date.today()
        summary = _seed_riverside(db, company, project, owner_id, data_date)
        db.commit()
        return {"created": True, "data_date": str(data_date), **summary}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    import sys

    print(json.dumps(seed_planning_demo(force="--force" in sys.argv), indent=2, default=str))
