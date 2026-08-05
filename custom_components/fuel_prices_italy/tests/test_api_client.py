from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest

from custom_components.fuel_prices_italy.api_client import InvalidData, MimitApiClient


@pytest.fixture
def client() -> MimitApiClient:
    return MimitApiClient(MagicMock())


def test_parse_stations_reads_the_registry(client, stations_csv_text):
    stations = client._parse_stations(stations_csv_text)

    by_id = {s["id"]: s for s in stations}
    assert by_id[1001]["manager"] == "ENI SPA"
    assert by_id[1001]["brand"] == "Agip Eni"
    assert by_id[1001]["city"] == "Roma"
    assert by_id[1001]["lat"] == pytest.approx(41.9)


def test_parse_stations_skips_the_mimit_preamble(client, stations_csv_text):
    """The file opens with an "Estrazione del ..." line before the real header."""
    assert len(client._parse_stations(stations_csv_text)) == 6


def test_parse_stations_accepts_comma_decimals(client):
    csv = (
        "Estrazione del 2026-05-22\n"
        "idImpianto|Gestore|Bandiera|Tipo Impianto|Nome Impianto|Indirizzo|Comune|Provincia|Latitudine|Longitudine\n"
        "7001|X|Y|Stradale|Z|Via A|Roma|RM|41,900000|12,480000\n"
    )
    assert client._parse_stations(csv)[0]["lat"] == pytest.approx(41.9)


def test_parse_stations_without_header_raises(client):
    with pytest.raises(InvalidData):
        client._parse_stations("some unrelated text\nwith no header at all\n")


def test_parse_stations_all_rows_unparsable_raises(client):
    csv = (
        "idImpianto|Gestore|Bandiera|Tipo Impianto|Nome Impianto|Indirizzo|Comune|Provincia|Latitudine|Longitudine\n"
        "8001|X|Y|Stradale|Z|Via A|Roma|RM||\n"
    )
    with pytest.raises(InvalidData):
        client._parse_stations(csv)


def test_parse_stations_logs_one_summary_not_one_line_per_row(client, caplog):
    """Real MIMIT data has hundreds of coordinate-less rows; one WARNING each floods
    the log hard enough that Home Assistant's own rate limiter kicks in."""
    header = (
        "Estrazione del 2026-05-22\n"
        "idImpianto|Gestore|Bandiera|Tipo Impianto|Nome Impianto|Indirizzo|Comune|Provincia|Latitudine|Longitudine\n"
    )
    rows = "".join(
        f"{9000 + i}|X|Y|Stradale|Z|Via A|Roma|RM||\n" for i in range(40)
    )
    good = "1001|ENI|Agip|Stradale|Z|Via Roma 1|Roma|RM|41.900000|12.480000\n"

    with caplog.at_level(logging.WARNING):
        stations = client._parse_stations(header + rows + good)

    assert len(stations) == 1
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "40" in warnings[0].getMessage()


def test_parse_stations_silent_when_every_row_is_valid(client, caplog):
    csv = (
        "idImpianto|Gestore|Bandiera|Tipo Impianto|Nome Impianto|Indirizzo|Comune|Provincia|Latitudine|Longitudine\n"
        "1001|ENI|Agip|Stradale|Z|Via Roma 1|Roma|RM|41.900000|12.480000\n"
    )
    with caplog.at_level(logging.WARNING):
        client._parse_stations(csv)

    assert [r for r in caplog.records if r.levelno == logging.WARNING] == []


def test_parse_prices_reads_the_daily_file(client, prices_csv_text):
    prices = client._parse_prices(prices_csv_text)

    assert prices
    first = prices[0]
    assert isinstance(first["id"], int)
    assert isinstance(first["price"], float)
    assert isinstance(first["is_self"], bool)


def test_parse_prices_without_header_raises(client):
    with pytest.raises(InvalidData):
        client._parse_prices("nothing useful here\n")
