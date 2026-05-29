#!/usr/bin/env python3
"""Development seed data for the PCS Port Community System.

Creates a realistic but entirely fictional dataset for local development,
integration testing, and demo purposes.

NEVER run this script in a production environment.
The script checks the ENVIRONMENT variable and refuses to run if it is set
to 'production'.  The Makefile wraps this check as a second safety gate.

Usage (from backend/ directory):
    python scripts/seed_dev_data.py
    make seed
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

# ── Path fix: add backend/ to sys.path so `import app` works ─────────────────
_backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

# ── Production guard — must run before any app imports ───────────────────────
if os.environ.get("ENVIRONMENT", "development").lower() == "production":
    print("✗ Refusing to seed data in a production environment.")
    sys.exit(1)

from passlib.context import CryptContext  # noqa: E402

from app.database import AsyncSessionLocal  # noqa: E402
from app.models.cargo import (  # noqa: E402
    CargoItem,
    CargoManifest,
    CargoType,
    ContainerSize,
    ItemCustomsStatus,
    ManifestCustomsStatus,
    SubmissionMethod,
    SubmissionStatus,
)
from app.models.stakeholder import Stakeholder, StakeholderType  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.models.vessel import VesselCall, VesselPurpose, VesselStatus, VesselType  # noqa: E402

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")

# All seed timestamps are relative to this anchor so the data is always
# "current" regardless of when the script is run.
NOW = datetime.now(timezone.utc)


# =============================================================================
# Helpers
# =============================================================================

def _id() -> uuid.UUID:
    return uuid.uuid4()


def _hash(password: str) -> str:
    return _pwd.hash(password)


def _future(days: float = 0, hours: float = 0) -> datetime:
    return NOW + timedelta(days=days, hours=hours)


def _past(days: float = 0, hours: float = 0) -> datetime:
    return NOW - timedelta(days=days, hours=hours)


# =============================================================================
# Seed data definitions
# =============================================================================

def _build_stakeholders() -> list[Stakeholder]:
    """5 stakeholders: 2 shipping lines, 2 freight forwarders, 1 surveyor."""
    approved = _past(days=60)
    return [
        Stakeholder(
            id=ORIENT_STAR_ID,
            name="Orient Star Shipping Co. LLC",
            stakeholder_type=StakeholderType.SHIPPING_LINE,
            license_number="SA-SL-2019-001",
            email="ops@orient-star.sa",
            phone="+966-12-4441000",
            address="King Abdulaziz Port, North Berth Administration, Jeddah 21441",
            country="SA",
            is_active=True,
            approved_at=approved,
            approved_by=None,
        ),
        Stakeholder(
            id=GULF_CONTAINER_ID,
            name="Gulf Container Lines DMCC",
            stakeholder_type=StakeholderType.SHIPPING_LINE,
            license_number="AE-SL-2020-047",
            email="jeddah@gulfcontainerlines.ae",
            phone="+966-12-6662000",
            address="Jeddah Islamic Port, P.O. Box 11445, Jeddah 21441",
            country="AE",
            is_active=True,
            approved_at=approved,
            approved_by=None,
        ),
        Stakeholder(
            id=DESERT_LOGISTICS_ID,
            name="Desert Logistics & Freight LLC",
            stakeholder_type=StakeholderType.FREIGHT_FORWARDER,
            license_number="SA-FF-2018-012",
            email="customs@desertlogistics.sa",
            phone="+966-12-5553000",
            address="Saudi Customs Brokers Building, Unit 7, Jeddah 21441",
            country="SA",
            is_active=True,
            approved_at=approved,
            approved_by=None,
        ),
        Stakeholder(
            id=ARABIAN_FREIGHT_ID,
            name="Arabian Customs Brokers Co.",
            stakeholder_type=StakeholderType.FREIGHT_FORWARDER,
            license_number="SA-FF-2021-088",
            email="info@arabiancustoms.sa",
            phone="+966-12-7774000",
            address="Port Commercial Zone, Block C, Office 204, Jeddah 21441",
            country="SA",
            is_active=True,
            approved_at=approved,
            approved_by=None,
        ),
        Stakeholder(
            id=RED_SEA_SURVEYORS_ID,
            name="Red Sea Marine Surveyors Ltd.",
            stakeholder_type=StakeholderType.SURVEYOR,
            license_number="SA-SV-2022-003",
            email="surveys@redsea-surveyors.sa",
            phone="+966-12-3335000",
            address="Marine Services Complex, Berth 14, Jeddah 21441",
            country="SA",
            is_active=True,
            approved_at=approved,
            approved_by=None,
        ),
    ]


def _build_users() -> list[User]:
    """One admin + representative users for each stakeholder."""
    dev_password = _hash("DevP@ss2024!")

    return [
        # Orient Star — shipping agent with admin rights (development convenience)
        User(
            id=_id(),
            stakeholder_id=ORIENT_STAR_ID,
            username="orient_admin",
            email="admin@orient-star.sa",
            hashed_password=dev_password,
            role=UserRole.ADMIN,
            is_active=True,
        ),
        User(
            id=_id(),
            stakeholder_id=ORIENT_STAR_ID,
            username="orient_agent_1",
            email="agent1@orient-star.sa",
            hashed_password=dev_password,
            role=UserRole.AGENT,
            is_active=True,
            last_login=_past(hours=3),
        ),
        # Gulf Container Lines
        User(
            id=_id(),
            stakeholder_id=GULF_CONTAINER_ID,
            username="gulf_agent_1",
            email="agent1@gulfcontainerlines.ae",
            hashed_password=dev_password,
            role=UserRole.AGENT,
            is_active=True,
            last_login=_past(hours=8),
        ),
        # Desert Logistics
        User(
            id=_id(),
            stakeholder_id=DESERT_LOGISTICS_ID,
            username="desert_ff_1",
            email="ff1@desertlogistics.sa",
            hashed_password=dev_password,
            role=UserRole.AGENT,
            is_active=True,
        ),
        # Arabian Customs
        User(
            id=_id(),
            stakeholder_id=ARABIAN_FREIGHT_ID,
            username="arabian_ff_1",
            email="ff1@arabiancustoms.sa",
            hashed_password=dev_password,
            role=UserRole.AGENT,
            is_active=True,
        ),
        # Red Sea Surveyors — viewer only (surveys are read-only in the portal)
        User(
            id=_id(),
            stakeholder_id=RED_SEA_SURVEYORS_ID,
            username="rss_surveyor_1",
            email="surveyor1@redsea-surveyors.sa",
            hashed_password=dev_password,
            role=UserRole.VIEWER,
            is_active=True,
        ),
        # Port operations operator (uses Orient Star as employer for seed simplicity)
        User(
            id=_id(),
            stakeholder_id=ORIENT_STAR_ID,
            username="port_operator_1",
            email="operator1@port.sa",
            hashed_password=dev_password,
            role=UserRole.OPERATOR,
            is_active=True,
            last_login=_past(minutes=15),
        ),
    ]


def _build_vessel_calls() -> list[VesselCall]:
    """10 vessel calls spanning all statuses to exercise the full lifecycle."""
    return [
        # ── EXPECTED (3 upcoming arrivals) ────────────────────────────────────
        VesselCall(
            id=VC_ORIENT_PEARL_ID,
            imo_number="9000001",
            vessel_name="ORIENT PEARL",
            vessel_type=VesselType.CONTAINER,
            flag_state="PA",
            loa=Decimal("399.80"),
            beam=Decimal("58.80"),
            draft_max=Decimal("16.00"),
            draft_arrival=Decimal("14.20"),
            gross_tonnage=220000,
            net_tonnage=110000,
            shipping_agent_id=ORIENT_STAR_ID,
            eta=_future(days=5),
            etd=_future(days=7),
            voyage_number="OPL-2024-W05A",
            last_port="CNSHA",
            next_port="AEDXB",
            purpose=VesselPurpose.IMPORT,
            status=VesselStatus.EXPECTED,
        ),
        VesselCall(
            id=_id(),
            imo_number="9000002",
            vessel_name="GULF CHAMPION",
            vessel_type=VesselType.CONTAINER,
            flag_state="LR",
            loa=Decimal("366.40"),
            beam=Decimal("51.20"),
            draft_max=Decimal("15.50"),
            draft_arrival=Decimal("13.80"),
            gross_tonnage=175000,
            net_tonnage=87500,
            shipping_agent_id=GULF_CONTAINER_ID,
            eta=_future(days=3),
            etd=_future(days=5),
            voyage_number="GCL-2024-073",
            last_port="SGSIN",
            next_port="SAJED",
            purpose=VesselPurpose.EXPORT,
            status=VesselStatus.EXPECTED,
        ),
        VesselCall(
            id=_id(),
            imo_number="9000003",
            vessel_name="RIYADH GRAIN",
            vessel_type=VesselType.BULK,
            flag_state="BS",
            loa=Decimal("225.00"),
            beam=Decimal("32.00"),
            draft_max=Decimal("14.20"),
            draft_arrival=Decimal("13.50"),
            gross_tonnage=42000,
            net_tonnage=28000,
            shipping_agent_id=ORIENT_STAR_ID,
            eta=_future(hours=28),
            etd=_future(days=4),
            voyage_number="RGR-2024-011",
            last_port="UAIZM",
            next_port="SADMM",
            purpose=VesselPurpose.IMPORT,
            status=VesselStatus.EXPECTED,
        ),
        # ── AT_ANCHORAGE (2 vessels waiting for berth) ────────────────────────
        VesselCall(
            id=_id(),
            imo_number="9000004",
            vessel_name="ARABIAN TANKER",
            vessel_type=VesselType.TANKER,
            flag_state="GR",
            loa=Decimal("332.00"),
            beam=Decimal("58.00"),
            draft_max=Decimal("21.00"),
            draft_arrival=Decimal("19.80"),
            gross_tonnage=155000,
            net_tonnage=95000,
            shipping_agent_id=ORIENT_STAR_ID,
            eta=_past(hours=8),
            ata=_past(hours=6),
            etd=_future(days=2),
            voyage_number="ART-2024-W04B",
            last_port="AEMNA",
            next_port="BHINB",
            purpose=VesselPurpose.IMPORT,
            status=VesselStatus.AT_ANCHORAGE,
        ),
        VesselCall(
            id=VC_JEDDAH_EXPRESS_ID,
            imo_number="9000005",
            vessel_name="JEDDAH EXPRESS",
            vessel_type=VesselType.CONTAINER,
            flag_state="MT",
            loa=Decimal("303.20"),
            beam=Decimal("43.20"),
            draft_max=Decimal("14.60"),
            draft_arrival=Decimal("12.90"),
            gross_tonnage=87500,
            net_tonnage=43750,
            shipping_agent_id=GULF_CONTAINER_ID,
            eta=_past(hours=14),
            ata=_past(hours=12),
            etd=_future(days=3),
            voyage_number="JEX-2024-044",
            last_port="INPAV",
            next_port="OMMCT",
            purpose=VesselPurpose.IMPORT,
            status=VesselStatus.AT_ANCHORAGE,
        ),
        # ── BERTHED (2 vessels with active cargo operations) ───────────────────
        VesselCall(
            id=VC_DESERT_FALCON_ID,
            imo_number="9000006",
            vessel_name="DESERT FALCON",
            vessel_type=VesselType.RORO,
            flag_state="IT",
            loa=Decimal("199.90"),
            beam=Decimal("30.50"),
            draft_max=Decimal("8.00"),
            draft_arrival=Decimal("7.20"),
            gross_tonnage=30000,
            net_tonnage=15000,
            shipping_agent_id=ORIENT_STAR_ID,
            eta=_past(days=3),
            ata=_past(days=2, hours=18),
            etd=_future(days=1),
            berth_assigned="RO-3",
            voyage_number="DFL-2024-W04A",
            last_port="TRTRL",
            next_port="EGPSD",
            purpose=VesselPurpose.IMPORT,
            status=VesselStatus.BERTHED,
        ),
        VesselCall(
            id=_id(),
            imo_number="9000007",
            vessel_name="KINGDOM BRIDGE",
            vessel_type=VesselType.GENERAL_CARGO,
            flag_state="CY",
            loa=Decimal("152.40"),
            beam=Decimal("22.80"),
            draft_max=Decimal("9.20"),
            draft_arrival=Decimal("8.40"),
            gross_tonnage=12500,
            net_tonnage=7500,
            shipping_agent_id=GULF_CONTAINER_ID,
            eta=_past(days=4),
            ata=_past(days=3, hours=14),
            etd=_future(hours=36),
            berth_assigned="GC-7",
            voyage_number="KBR-2024-018",
            last_port="GRPIR",
            next_port="SADMM",
            purpose=VesselPurpose.TRANSIT,
            status=VesselStatus.BERTHED,
        ),
        # ── DEPARTED (2 completed vessel calls — historical records) ──────────
        VesselCall(
            id=VC_DAMMAM_QUEEN_ID,
            imo_number="9000008",
            vessel_name="DAMMAM QUEEN",
            vessel_type=VesselType.CONTAINER,
            flag_state="PA",
            loa=Decimal("294.10"),
            beam=Decimal("32.20"),
            draft_max=Decimal("13.60"),
            draft_arrival=Decimal("12.10"),
            gross_tonnage=52000,
            net_tonnage=30000,
            shipping_agent_id=ORIENT_STAR_ID,
            eta=_past(days=7),
            ata=_past(days=7, hours=2),
            etd=_past(days=5),
            atd=_past(days=5, hours=4),
            berth_assigned="N-12",
            voyage_number="DQN-2024-W03B",
            last_port="PKKAR",
            next_port="EGPSD",
            purpose=VesselPurpose.EXPORT,
            status=VesselStatus.DEPARTED,
        ),
        VesselCall(
            id=_id(),
            imo_number="9000009",
            vessel_name="RED SEA STAR",
            vessel_type=VesselType.TANKER,
            flag_state="MH",
            loa=Decimal("274.00"),
            beam=Decimal("48.00"),
            draft_max=Decimal("17.00"),
            draft_arrival=Decimal("16.20"),
            gross_tonnage=62000,
            net_tonnage=36000,
            shipping_agent_id=GULF_CONTAINER_ID,
            eta=_past(days=14),
            ata=_past(days=14, hours=3),
            etd=_past(days=12),
            atd=_past(days=12, hours=6),
            berth_assigned="T-2",
            voyage_number="RSS-2024-W02A",
            last_port="AEFUJ",
            next_port="PKQAS",
            purpose=VesselPurpose.BUNKERING,
            status=VesselStatus.DEPARTED,
        ),
        # ── CANCELLED (1 cancelled call) ───────────────────────────────────────
        VesselCall(
            id=_id(),
            imo_number="9000010",
            vessel_name="CORAL VENTURE",
            vessel_type=VesselType.BULK,
            flag_state="SG",
            loa=Decimal("189.90"),
            beam=Decimal("28.40"),
            draft_max=Decimal("11.50"),
            draft_arrival=Decimal("10.80"),
            gross_tonnage=25000,
            net_tonnage=15000,
            shipping_agent_id=ORIENT_STAR_ID,
            eta=_future(days=2),
            etd=_future(days=5),
            voyage_number="CVT-2024-009",
            last_port="LKCMB",
            next_port="SADMM",
            purpose=VesselPurpose.IMPORT,
            status=VesselStatus.CANCELLED,
        ),
    ]


def _build_cargo_manifests() -> list[CargoManifest]:
    """3 manifests at different stages: draft, submitted, and cleared."""
    return [
        # Manifest for DESERT FALCON (BERTHED) — submitted and under review
        CargoManifest(
            id=MANIFEST_FALCON_ID,
            vessel_call_id=VC_DESERT_FALCON_ID,
            manifest_number="PCS-MAN-2024-0006",
            total_containers=42,
            total_weight_mt=Decimal("892.500"),
            submission_method=SubmissionMethod.API,
            submission_status=SubmissionStatus.SUBMITTED,
            customs_status=ManifestCustomsStatus.PENDING,
            submitted_by=DESERT_LOGISTICS_ID,
            submitted_at=_past(days=4),
        ),
        # Manifest for DAMMAM QUEEN (DEPARTED) — fully cleared
        CargoManifest(
            id=MANIFEST_QUEEN_ID,
            vessel_call_id=VC_DAMMAM_QUEEN_ID,
            manifest_number="PCS-MAN-2024-0008",
            total_containers=115,
            total_weight_mt=Decimal("2340.750"),
            submission_method=SubmissionMethod.EDI,
            submission_status=SubmissionStatus.ACCEPTED,
            customs_status=ManifestCustomsStatus.CLEARED,
            submitted_by=ARABIAN_FREIGHT_ID,
            submitted_at=_past(days=9),
        ),
        # Manifest for JEDDAH EXPRESS (AT_ANCHORAGE) — draft not yet submitted
        CargoManifest(
            id=_id(),
            vessel_call_id=VC_JEDDAH_EXPRESS_ID,
            manifest_number="PCS-MAN-2024-0005",
            total_containers=87,
            total_weight_mt=Decimal("1650.200"),
            submission_method=SubmissionMethod.PORTAL,
            submission_status=SubmissionStatus.DRAFT,
            customs_status=ManifestCustomsStatus.PENDING,
            submitted_by=DESERT_LOGISTICS_ID,
            submitted_at=_past(hours=10),
        ),
    ]


def _build_cargo_items() -> list[CargoItem]:
    """Mix of general, dangerous goods, and reefer containers."""
    return [
        # ── Manifest for DESERT FALCON (SUBMITTED / PENDING) ──────────────────
        CargoItem(
            id=_id(),
            manifest_id=MANIFEST_FALCON_ID,
            container_number="ABCU0000001",
            container_size=ContainerSize.HC_40,
            cargo_type=CargoType.GENERAL,
            commodity_description="Consumer electronics — flat-panel TVs and accessories",
            hs_code="8528720000",
            weight_kg=Decimal("21500.000"),
            volume_cbm=Decimal("67.200"),
            shipper_name="Shanghai Electronics Co. Ltd.",
            consignee_name="Riyadh Electronics Trading LLC",
            bill_of_lading_number="OOLU-JED-2024-0061",
            seal_number="TW-4456712",
            customs_status=ItemCustomsStatus.PENDING,
        ),
        CargoItem(
            id=_id(),
            manifest_id=MANIFEST_FALCON_ID,
            container_number="MSCU0000002",
            container_size=ContainerSize.GP_20,
            cargo_type=CargoType.DANGEROUS,
            commodity_description="Industrial solvents — acetone (Class 3 flammable liquid)",
            hs_code="2914110000",
            weight_kg=Decimal("18000.000"),
            volume_cbm=Decimal("28.000"),
            shipper_name="Petrochemical Supplies GmbH",
            consignee_name="Saudi Industrial Chemicals LLC",
            bill_of_lading_number="MSCU-JED-2024-0045",
            seal_number="DE-7812345",
            imdg_class="3",
            un_number="1090",
            customs_status=ItemCustomsStatus.HELD,
        ),
        CargoItem(
            id=_id(),
            manifest_id=MANIFEST_FALCON_ID,
            container_number="TGHU0000003",
            container_size=ContainerSize.HC_40,
            cargo_type=CargoType.REEFER,
            commodity_description="Frozen halal chicken — IQF whole birds",
            hs_code="0207140000",
            weight_kg=Decimal("25000.000"),
            volume_cbm=Decimal("67.000"),
            shipper_name="Brasil Halal Foods S.A.",
            consignee_name="Al-Marai Food Distribution Co.",
            bill_of_lading_number="HLXU-JED-2024-0033",
            seal_number="BR-5523891",
            reefer_temp_celsius=Decimal("-18.00"),
            customs_status=ItemCustomsStatus.PENDING,
        ),
        # ── Manifest for DAMMAM QUEEN (ACCEPTED / CLEARED) ────────────────────
        CargoItem(
            id=_id(),
            manifest_id=MANIFEST_QUEEN_ID,
            container_number="CSNU0000004",
            container_size=ContainerSize.HC_40,
            cargo_type=CargoType.GENERAL,
            commodity_description="Textiles and apparel — men's formal wear",
            hs_code="6203420000",
            weight_kg=Decimal("12400.000"),
            volume_cbm=Decimal("65.000"),
            shipper_name="Bangladesh Garments Ltd.",
            consignee_name="Aziz Fashion Group KSA",
            bill_of_lading_number="OOLU-DMM-2024-0012",
            seal_number="BD-9901234",
            customs_status=ItemCustomsStatus.CLEARED,
        ),
        CargoItem(
            id=_id(),
            manifest_id=MANIFEST_QUEEN_ID,
            container_number="MSKU0000005",
            container_size=ContainerSize.GP_40,
            cargo_type=CargoType.GENERAL,
            commodity_description="Industrial machinery — CNC milling components",
            hs_code="8457100000",
            weight_kg=Decimal("28000.000"),
            volume_cbm=Decimal("60.000"),
            shipper_name="Haas Automation Inc.",
            consignee_name="Saudi Advanced Manufacturing Co.",
            bill_of_lading_number="MSCU-DMM-2024-0019",
            seal_number="US-1234567",
            customs_status=ItemCustomsStatus.DUTY_PAID,
        ),
        CargoItem(
            id=_id(),
            manifest_id=MANIFEST_QUEEN_ID,
            container_number="BICU0000006",
            container_size=ContainerSize.HC_40,
            cargo_type=CargoType.REEFER,
            commodity_description="Pharmaceutical products — vaccines (cold chain)",
            hs_code="3002200000",
            weight_kg=Decimal("8500.000"),
            volume_cbm=Decimal("55.000"),
            shipper_name="Pfizer Manufacturing Belgium NV",
            consignee_name="MOH Central Pharmacy Stores, KSA",
            bill_of_lading_number="BIGU-DMM-2024-0007",
            seal_number="BE-0056789",
            reefer_temp_celsius=Decimal("2.00"),
            customs_status=ItemCustomsStatus.CLEARED,
        ),
        CargoItem(
            id=_id(),
            manifest_id=MANIFEST_QUEEN_ID,
            container_number="HLXU0000007",
            container_size=ContainerSize.GP_20,
            cargo_type=CargoType.GENERAL,
            commodity_description="Automotive spare parts — engine components",
            hs_code="8409990000",
            weight_kg=Decimal("19200.000"),
            volume_cbm=Decimal("28.500"),
            shipper_name="Toyota Motor Corporation Parts",
            consignee_name="Abdul Latif Jameel Co. Ltd.",
            bill_of_lading_number="HLXU-DMM-2024-0022",
            seal_number="JP-4412389",
            customs_status=ItemCustomsStatus.CLEARED,
        ),
    ]


# =============================================================================
# Stable IDs — defined at module level so FK references are consistent
# =============================================================================

ORIENT_STAR_ID        = uuid.UUID("11000000-0000-0000-0000-000000000001")
GULF_CONTAINER_ID     = uuid.UUID("11000000-0000-0000-0000-000000000002")
DESERT_LOGISTICS_ID   = uuid.UUID("11000000-0000-0000-0000-000000000003")
ARABIAN_FREIGHT_ID    = uuid.UUID("11000000-0000-0000-0000-000000000004")
RED_SEA_SURVEYORS_ID  = uuid.UUID("11000000-0000-0000-0000-000000000005")

VC_ORIENT_PEARL_ID    = uuid.UUID("22000000-0000-0000-0000-000000000001")
VC_JEDDAH_EXPRESS_ID  = uuid.UUID("22000000-0000-0000-0000-000000000005")
VC_DESERT_FALCON_ID   = uuid.UUID("22000000-0000-0000-0000-000000000006")
VC_DAMMAM_QUEEN_ID    = uuid.UUID("22000000-0000-0000-0000-000000000008")

MANIFEST_FALCON_ID    = uuid.UUID("33000000-0000-0000-0000-000000000006")
MANIFEST_QUEEN_ID     = uuid.UUID("33000000-0000-0000-0000-000000000008")


# =============================================================================
# Main
# =============================================================================

async def seed() -> None:
    print("\n  PCS Development Seed Data")
    print("  " + "─" * 48)

    async with AsyncSessionLocal() as session:
        # Clear existing data in reverse FK order
        print("  Truncating existing tables...")
        from sqlalchemy import text
        await session.execute(
            text("TRUNCATE TABLE cargo_items, cargo_manifests, vessel_calls, users, stakeholders CASCADE")
        )
        await session.commit()

        # Insert in FK-safe order
        stakeholders = _build_stakeholders()
        session.add_all(stakeholders)
        await session.flush()
        print(f"  ✓ {len(stakeholders)} stakeholders")

        users = _build_users()
        session.add_all(users)
        await session.flush()
        print(f"  ✓ {len(users)} users  (password: DevP@ss2024!)")

        vessel_calls = _build_vessel_calls()
        session.add_all(vessel_calls)
        await session.flush()
        statuses = [vc.status.value for vc in vessel_calls]
        print(f"  ✓ {len(vessel_calls)} vessel calls  ({', '.join(sorted(set(statuses)))})")

        manifests = _build_cargo_manifests()
        session.add_all(manifests)
        await session.flush()
        print(f"  ✓ {len(manifests)} cargo manifests")

        items = _build_cargo_items()
        session.add_all(items)
        await session.flush()
        print(f"  ✓ {len(items)} cargo items")

        await session.commit()

    print("\n  Seed complete.  Stable IDs for development use:")
    print(f"    Orient Star stakeholder : {ORIENT_STAR_ID}")
    print(f"    ORIENT PEARL vessel call: {VC_ORIENT_PEARL_ID}")
    print(f"    DESERT FALCON vessel    : {VC_DESERT_FALCON_ID}")
    print(f"    Falcon manifest         : {MANIFEST_FALCON_ID}")
    print()


if __name__ == "__main__":
    asyncio.run(seed())
