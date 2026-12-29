"""Unit tests for the AIS integration service.

All tests are pure-function or lightly-mocked.  No live DB, Redis, or
Kafka connections are needed — those are injected as AsyncMock objects
following the same pattern as tests/conftest.py.

Coverage targets:
  - AIS ETA parsing: normal, slash-separator, year rollover, sentinel
    values, malformed strings
  - Navigation status → PCS VesselStatus mapping (all meaningful codes)
  - ETA deviation logic (below/above threshold, no active call, no AIS ETA)
  - Haversine distance sanity check
  - MarineTraffic response parser (columnar and key-value formats)
  - AISHub response parser
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Env vars must be set before any app module is imported
os.environ.setdefault("DATABASE_URL",   "postgresql://pcs:test@localhost/pcs_test")
os.environ.setdefault("REDIS_URL",      "redis://localhost:6379/0")
os.environ.setdefault("KAFKA_BROKERS",  "localhost:9092")
os.environ.setdefault("KAFKA_USERNAME", "test_user")
os.environ.setdefault("KAFKA_PASSWORD", "test_pass")
os.environ.setdefault("SECRET_KEY",     "x" * 64)
os.environ.setdefault("ENVIRONMENT",    "development")
os.environ.setdefault("AIS_API_KEY",    "test_key")

from app.models.vessel import VesselCall, VesselStatus  # noqa: E402
from app.services.ais_integration import (  # noqa: E402
    AISIntegrationService,
    AISMessage,
    _haversine_nm,
    _parse_ais_eta,
    _parse_aishub_response,
    _parse_marinetraffic_response,
)

# ─── Reference datetime for reproducible tests ────────────────────────────────
_NOW = datetime(2026, 5, 29, 10, 0, 0, tzinfo=timezone.utc)

# ─── A minimal AIS message used across multiple tests ─────────────────────────
def _make_ais(
    imo: str = "9654321",
    nav_status: int = 0,
    lat: float = 26.4028,
    lon: float = 50.1101,
    eta_raw: str | None = "05-29 14:00",
    sog: float = 12.5,
) -> AISMessage:
    return AISMessage(
        mmsi="636015891",
        imo=imo,
        vessel_name="MAERSK JEDDAH",
        latitude=lat,
        longitude=lon,
        speed_over_ground=sog,
        course_over_ground=180.0,
        heading=180,
        navigation_status=nav_status,
        eta_raw=eta_raw,
        timestamp=_NOW,
    )


# =============================================================================
# AIS ETA parsing
# =============================================================================

class TestParseAisEta:

    def test_normal_future_date(self):
        # ETA tomorrow → same year
        result = _parse_ais_eta("05-30 08:00", _now=_NOW)
        assert result == datetime(2026, 5, 30, 8, 0, tzinfo=timezone.utc)

    def test_slash_separator(self):
        # MarineTraffic uses MM/DD HH:MM format
        result = _parse_ais_eta("05/30 08:00", _now=_NOW)
        assert result == datetime(2026, 5, 30, 8, 0, tzinfo=timezone.utc)

    def test_utc_suffix_stripped(self):
        result = _parse_ais_eta("05-30 08:00 UTC", _now=_NOW)
        assert result == datetime(2026, 5, 30, 8, 0, tzinfo=timezone.utc)

    def test_year_rollover_december_to_january(self):
        # On Dec 31, an ETA of Jan 5 must resolve to next year
        dec31 = datetime(2026, 12, 31, 23, 0, tzinfo=timezone.utc)
        result = _parse_ais_eta("01-05 06:00", _now=dec31)
        assert result is not None
        assert result.year == 2027
        assert result.month == 1
        assert result.day == 5

    def test_year_rollover_slightly_past(self):
        # ETA date was 2 days ago in the current year → next year
        two_days_ago = _NOW - timedelta(days=2)
        month = two_days_ago.month
        day  = two_days_ago.day
        result = _parse_ais_eta(f"{month:02d}-{day:02d} 00:00", _now=_NOW)
        assert result is not None
        assert result.year == 2027

    def test_same_day_not_rolled_over(self):
        # An ETA later today is still in the same year
        result = _parse_ais_eta("05-29 18:00", _now=_NOW)
        assert result is not None
        assert result.year == 2026

    def test_sentinel_month_zero(self):
        # AIS "not available" for month
        assert _parse_ais_eta("00-15 10:00", _now=_NOW) is None

    def test_sentinel_day_zero(self):
        assert _parse_ais_eta("05-00 10:00", _now=_NOW) is None

    def test_sentinel_hour_24(self):
        assert _parse_ais_eta("05-29 24:00", _now=_NOW) is None

    def test_sentinel_minute_60(self):
        assert _parse_ais_eta("05-29 10:60", _now=_NOW) is None

    def test_empty_string(self):
        assert _parse_ais_eta("", _now=_NOW) is None

    def test_none_input(self):
        assert _parse_ais_eta(None, _now=_NOW) is None  # type: ignore[arg-type]

    def test_garbled_string(self):
        assert _parse_ais_eta("NOT AVAILABLE", _now=_NOW) is None

    def test_partial_string(self):
        assert _parse_ais_eta("05-29", _now=_NOW) is None

    def test_invalid_day_for_month(self):
        # Feb 30 doesn't exist
        assert _parse_ais_eta("02-30 10:00", _now=_NOW) is None


# =============================================================================
# Haversine distance
# =============================================================================

class TestHaversine:

    def test_same_point_is_zero(self):
        assert _haversine_nm(26.4028, 50.1101, 26.4028, 50.1101) == pytest.approx(0.0, abs=1e-6)

    def test_known_distance_dammam_to_bahrain(self):
        # By hand: 0.1667° of latitude = 10.0 nm, 0.4759° of longitude at 26.3°N = 25.6 nm, so 27.5 nm
        dist = _haversine_nm(26.4028, 50.1101, 26.2361, 50.5860)
        assert dist == pytest.approx(27.5, abs=0.1)

    def test_far_vessel_exceeds_50nm(self):
        # Dubai port (25.27°N, 55.30°E) is ~330 nm from Dammam
        dist = _haversine_nm(26.4028, 50.1101, 25.27, 55.30)
        assert dist > 50.0


# =============================================================================
# Navigation status mapping
# =============================================================================

class TestMatchNavigationStatus:

    @pytest.fixture
    def service(self) -> AISIntegrationService:
        return AISIntegrationService()

    @pytest.mark.asyncio
    async def test_underway_far_is_expected(self, service):
        # 26°N, 55°E is ~330 nm from Dammam — well outside 50 nm
        msg = _make_ais(nav_status=0, lat=26.0, lon=55.0)
        result = await service.match_navigation_status(msg)
        assert result == VesselStatus.EXPECTED

    @pytest.mark.asyncio
    async def test_underway_near_is_at_anchorage(self, service):
        # At Bahrain (~35 nm away) — within the 50 nm threshold
        msg = _make_ais(nav_status=0, lat=26.2361, lon=50.5860)
        result = await service.match_navigation_status(msg)
        assert result == VesselStatus.AT_ANCHORAGE

    @pytest.mark.asyncio
    async def test_sailing_far_is_expected(self, service):
        # Nav status 8 (under way sailing) behaves like status 0
        msg = _make_ais(nav_status=8, lat=26.0, lon=55.0)
        result = await service.match_navigation_status(msg)
        assert result == VesselStatus.EXPECTED

    @pytest.mark.asyncio
    async def test_anchored_is_at_anchorage(self, service):
        msg = _make_ais(nav_status=1)
        result = await service.match_navigation_status(msg)
        assert result == VesselStatus.AT_ANCHORAGE

    @pytest.mark.asyncio
    async def test_moored_is_berthed(self, service):
        msg = _make_ais(nav_status=5)
        result = await service.match_navigation_status(msg)
        assert result == VesselStatus.BERTHED

    @pytest.mark.asyncio
    async def test_not_under_command_returns_none(self, service):
        msg = _make_ais(nav_status=2)
        result = await service.match_navigation_status(msg)
        assert result is None

    @pytest.mark.asyncio
    async def test_fishing_returns_none(self, service):
        msg = _make_ais(nav_status=7)
        result = await service.match_navigation_status(msg)
        assert result is None

    @pytest.mark.asyncio
    async def test_undefined_15_returns_none(self, service):
        msg = _make_ais(nav_status=15)
        result = await service.match_navigation_status(msg)
        assert result is None


# =============================================================================
# ETA deviation and DB update logic
# =============================================================================

# A fixed calendar date turns into "next year" once it passes, so the ETA is relative to today.
FUTURE_ETA = (datetime.now(timezone.utc) + timedelta(days=10)).replace(hour=12, minute=0, second=0, microsecond=0)


def _make_vessel_call(imo: str, eta: datetime) -> VesselCall:
    """Build an in-memory VesselCall ORM object (no DB session required)."""
    v = VesselCall()
    v.id = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001")
    v.imo_number = imo
    v.vessel_name = "MAERSK JEDDAH"
    v.status = VesselStatus.EXPECTED
    v.eta = eta
    return v


class TestUpdateVesselEtaFromAis:

    @pytest.fixture
    def service(self) -> AISIntegrationService:
        return AISIntegrationService()

    @pytest.fixture
    def mock_redis(self) -> AsyncMock:
        r = AsyncMock()
        r.get.return_value = None
        r.set.return_value = True
        r.delete.return_value = 1
        return r

    @pytest.fixture
    def mock_kafka(self) -> AsyncMock:
        k = AsyncMock()
        k.send.return_value = None
        return k

    @pytest.fixture
    def mock_db(self) -> AsyncMock:
        session = AsyncMock()
        session.flush.return_value = None
        session.refresh.return_value = None
        return session

    @pytest.mark.asyncio
    async def test_update_when_deviation_exceeds_threshold(
        self, service, mock_db, mock_redis, mock_kafka
    ):
        pcs_eta = FUTURE_ETA
        # AIS says 14:00 — 2 h deviation, exceeds 30-min threshold
        ais_msg = _make_ais(imo="9654321", eta_raw=f"{FUTURE_ETA + timedelta(hours=2):%m-%d %H:%M}")

        vessel = _make_vessel_call("9654321", pcs_eta)
        scalar_result = MagicMock()
        scalar_result.scalar_one_or_none.return_value = vessel
        mock_db.execute.return_value = scalar_result

        with patch("app.services.ais_integration._parse_ais_eta", wraps=_parse_ais_eta):
            result = await service.update_vessel_eta_from_ais(
                mock_db, mock_redis, mock_kafka, ais_msg
            )

        assert result is True
        assert vessel.eta == FUTURE_ETA + timedelta(hours=2)
        mock_db.flush.assert_awaited_once()
        mock_redis.delete.assert_awaited_once()
        mock_kafka.send.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_no_update_when_deviation_below_threshold(
        self, service, mock_db, mock_redis, mock_kafka
    ):
        pcs_eta = FUTURE_ETA
        # AIS says 12:10 — only 10 min deviation, below 30-min threshold
        ais_msg = _make_ais(imo="9654321", eta_raw=f"{FUTURE_ETA + timedelta(minutes=10):%m-%d %H:%M}")

        vessel = _make_vessel_call("9654321", pcs_eta)
        scalar_result = MagicMock()
        scalar_result.scalar_one_or_none.return_value = vessel
        mock_db.execute.return_value = scalar_result

        result = await service.update_vessel_eta_from_ais(
            mock_db, mock_redis, mock_kafka, ais_msg
        )

        assert result is False
        mock_db.flush.assert_not_awaited()
        mock_kafka.send.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_no_update_when_ais_eta_missing(
        self, service, mock_db, mock_redis, mock_kafka
    ):
        pcs_eta = FUTURE_ETA
        ais_msg = _make_ais(imo="9654321", eta_raw=None)

        vessel = _make_vessel_call("9654321", pcs_eta)
        scalar_result = MagicMock()
        scalar_result.scalar_one_or_none.return_value = vessel
        mock_db.execute.return_value = scalar_result

        result = await service.update_vessel_eta_from_ais(
            mock_db, mock_redis, mock_kafka, ais_msg
        )

        assert result is False
        mock_kafka.send.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_no_update_when_no_active_call(
        self, service, mock_db, mock_redis, mock_kafka
    ):
        ais_msg = _make_ais(imo="9999999", eta_raw="05-29 14:00")

        scalar_result = MagicMock()
        scalar_result.scalar_one_or_none.return_value = None   # no vessel call found
        mock_db.execute.return_value = scalar_result

        result = await service.update_vessel_eta_from_ais(
            mock_db, mock_redis, mock_kafka, ais_msg
        )

        assert result is False

    @pytest.mark.asyncio
    async def test_no_update_when_imo_missing_from_ais_msg(
        self, service, mock_db, mock_redis, mock_kafka
    ):
        ais_msg = _make_ais(imo="9654321", eta_raw="05-29 14:00")
        ais_msg = ais_msg.model_copy(update={"imo": None})

        result = await service.update_vessel_eta_from_ais(
            mock_db, mock_redis, mock_kafka, ais_msg
        )

        assert result is False
        mock_db.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_kafka_failure_does_not_raise(
        self, service, mock_db, mock_redis, mock_kafka
    ):
        pcs_eta = FUTURE_ETA
        ais_msg = _make_ais(imo="9654321", eta_raw="05-29 15:00")

        vessel = _make_vessel_call("9654321", pcs_eta)
        scalar_result = MagicMock()
        scalar_result.scalar_one_or_none.return_value = vessel
        mock_db.execute.return_value = scalar_result
        mock_kafka.send.side_effect = RuntimeError("broker unavailable")

        # Should not raise even if Kafka fails
        result = await service.update_vessel_eta_from_ais(
            mock_db, mock_redis, mock_kafka, ais_msg
        )

        assert result is True  # DB was still updated


# =============================================================================
# MarineTraffic response parser
# =============================================================================

class TestParseMarinetrafficResponse:

    _KV_RESPONSE = {
        "DATA": [
            {
                "MMSI": "636015891",
                "IMO": "9654321",
                "SHIPNAME": "MAERSK JEDDAH",
                "LAT": "26.3321",
                "LON": "50.2234",
                "SPEED": "12.5",
                "COURSE": "180",
                "HEADING": "180",
                "STATUS": "0",
                "TIMESTAMP": "2026-05-29 06:00:00 UTC",
                "ETA": "05/29 11:30",
            }
        ]
    }

    _COLUMNAR_RESPONSE = [
        ["MMSI", "IMO", "SHIPNAME", "LAT", "LON", "SPEED", "COURSE", "HEADING",
         "STATUS", "TIMESTAMP", "ETA"],
        ["636015891", "9654321", "MAERSK JEDDAH", "26.3321", "50.2234",
         "12.5", "180", "180", "0", "2026-05-29 06:00:00", "05/29 11:30"],
    ]

    def test_parses_key_value_format(self):
        messages = _parse_marinetraffic_response(self._KV_RESPONSE)
        assert len(messages) == 1
        m = messages[0]
        assert m.mmsi == "636015891"
        assert m.imo == "9654321"
        assert m.vessel_name == "MAERSK JEDDAH"
        assert m.latitude == pytest.approx(26.3321)
        assert m.longitude == pytest.approx(50.2234)
        assert m.speed_over_ground == pytest.approx(12.5)
        assert m.navigation_status == 0
        assert m.eta_raw == "05/29 11:30"
        assert m.timestamp == datetime(2026, 5, 29, 6, 0, 0, tzinfo=timezone.utc)

    def test_parses_columnar_format(self):
        messages = _parse_marinetraffic_response(self._COLUMNAR_RESPONSE)
        assert len(messages) == 1
        assert messages[0].imo == "9654321"

    def test_empty_data_returns_empty_list(self):
        assert _parse_marinetraffic_response({"DATA": []}) == []
        assert _parse_marinetraffic_response([]) == []

    def test_bad_row_is_skipped(self):
        bad = {"DATA": [{"MMSI": "bad", "LAT": "NOT_A_FLOAT"}]}
        messages = _parse_marinetraffic_response(bad)
        assert messages == []

    def test_speed_tenths_of_knots_normalised(self):
        # Some MT responses give speed × 10 (e.g., "125" = 12.5 knots)
        row = dict(self._KV_RESPONSE["DATA"][0], SPEED="125")
        messages = _parse_marinetraffic_response({"DATA": [row]})
        assert messages[0].speed_over_ground == pytest.approx(12.5)


# =============================================================================
# AISHub response parser
# =============================================================================

class TestParseAishubResponse:

    _AISHUB_RESPONSE = [
        [{"ERROR": False, "USERNAME": "testuser", "FORMAT": 1}],
        [
            {
                "MMSI": 123456789,
                "IMO": 9654321,
                "NAME": "MAERSK JEDDAH",
                "LATITUDE": 26.3321,
                "LONGITUDE": 50.2234,
                "SPEED": 125,       # tenths of knots
                "COURSE": 1800,     # tenths of degrees
                "HEADING": 180,
                "NAVSTAT": 0,
                "TIME": 1748506800,  # Unix timestamp
                "ETA": "05-29 11:30",
            }
        ],
    ]

    def test_parses_correctly(self):
        messages = _parse_aishub_response(self._AISHUB_RESPONSE)
        assert len(messages) == 1
        m = messages[0]
        assert m.imo == "9654321"
        assert m.speed_over_ground == pytest.approx(12.5)
        assert m.course_over_ground == pytest.approx(180.0)
        assert m.eta_raw == "05-29 11:30"

    def test_empty_response_returns_empty(self):
        assert _parse_aishub_response([]) == []
        assert _parse_aishub_response([[{"ERROR": False}]]) == []

    def test_bad_row_is_skipped(self):
        bad = [[{"ERROR": False}], [{"MMSI": "bad", "LATITUDE": "oops"}]]
        assert _parse_aishub_response(bad) == []
