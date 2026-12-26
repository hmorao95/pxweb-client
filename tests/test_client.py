"""This module tests :class:`pxweb.PxWebClient` against mocked v1 and v2 services."""

from __future__ import annotations  # For postponed evaluation of annotations

import json  # For the body of a made-up catalogue answer
import logging  # For capturing log lines
from urllib.parse import parse_qs, urlsplit  # For reading what a request asks for

import pandas as pd  # For expected timestamps and written files
import pytest  # For approximate values and expected errors
import requests  # For a caller's session and transport errors
import responses  # For mocking the services
from responses import matchers  # For matching query parameters
from wrapkit.http import RateLimitError  # For refusing a faster request rate
from wrapkit.testing import FakeSession  # For a session the caller keeps open

import pxweb  # For the package version
from pxweb import (
    BotChallengeError,  # For the bot-page error
    PxWebClient,  # For the client under test
    PxWebError,  # For the package's base error
    PxWebHTTPError,  # For the HTTP error
    list_presets,  # For the presets table
)
from pxweb.client import _api_from_url  # For guessing the API version
from tests.conftest import (
    HAGSTOFA,  # For the Statistics Iceland URL
    SCB,  # For the Statistics Sweden URL
    STATFIN,  # For the Statistics Finland URL
    add_json,  # For registering mocked answers
    body_of,  # For reading sent request bodies
    load,  # For loading fixture answers
)

SCB_META = f"{SCB}/tables/TAB6596/metadata"
SCB_DATA = f"{SCB}/tables/TAB6596/data"
STATFIN_TABLE = f"{STATFIN}/en/StatFin/khi/11xs.px"


# -- presets and construction ----------------------------------------------


def test_list_presets():
    """This function checks that list_presets gives one row per preset, with its rate limit."""
    table = list_presets()
    assert set(table["preset"]) == {
        "scb",
        "statfin",
        "hagstofa",
        "asub",
        "statgl",
        "ssb",
    }
    rates = dict(zip(table["preset"], table["rate_limit"], strict=True))
    assert str(rates["scb"]).startswith("1 request every 1 s")


def test_client_from_preset(scb, statfin):
    """This function checks that a preset sets the API version, database, language and limits."""
    assert scb.api == "v2"
    assert scb.database is None
    assert scb.cell_limit() == 100_000
    assert statfin.api == "v1"
    assert statfin.database == "StatFin"
    assert "database='StatFin'" in repr(statfin)
    assert repr(scb) == f"PxWebClient(api='v2', base_url='{SCB}', lang='en')"


def test_client_from_base_url():
    """This function checks that a base URL guesses its version; a preset's URL takes the preset's limits."""
    client = PxWebClient(base_url=f"{STATFIN}/", database="StatFin_Passiivi", lang="FI")
    assert client.preset is not None
    assert client.preset.name == "statfin"
    assert client.database == "StatFin_Passiivi"
    assert client.lang == "fi"
    other = PxWebClient(base_url="https://example.org/api/v2")
    assert other.preset is None
    assert other.api == "v2"
    assert other.rate_limit.requests_per_second == pytest.approx(1.0)
    assert _api_from_url("https://data.ssb.no/api/pxwebapi/v2") == "v2"
    assert _api_from_url("https://host/PXWeb/api/v1") == "v1"


def test_client_rejects_bad_options():
    """This function checks that bad options fail early."""
    with pytest.raises(ValueError, match="preset or a base_url"):
        PxWebClient(None)
    with pytest.raises(ValueError, match="api must be"):
        PxWebClient(base_url="https://example.org/api", api="v3")
    with pytest.raises(ValueError, match="max_cells must be positive"):
        PxWebClient("scb", max_cells=0)
    with pytest.raises(RateLimitError):
        PxWebClient("scb", requests_per_second=5)


@responses.activate
def test_session_and_user_agent():
    """This function checks that a caller's session is used; every request names the client."""
    add_json("GET", f"{SCB}/config", "scb_config")
    session = requests.Session()
    with PxWebClient("scb", session=session) as client:
        assert client._session is session
        client.config()
    assert (
        f"pxweb-api-client/{pxweb.__version__}"
        in responses.calls[0].request.headers["User-Agent"]
    )


# -- v2: Statistics Sweden ----------------------------------------------------


@responses.activate
def test_v2_config_and_cell_limit():
    """This function checks that v2 /config is read once; a custom service takes its cap from it."""
    add_json("GET", "https://example.org/api/v2/config", "scb_config")
    client = PxWebClient(base_url="https://example.org/api/v2")
    assert client.cell_limit() == 150_000
    assert client.config()["maxCallsPerTimeWindow"] == 30
    assert len(responses.calls) == 1
    assert (
        PxWebClient(base_url="https://example.org/api/v2", max_cells=5).cell_limit()
        == 5
    )


@responses.activate
def test_v1_config_without_a_cap_falls_back():
    """This function checks that a configuration without a cell cap gives the default."""
    responses.add(
        responses.GET, "https://example.org/api/v1/en/?config", json={"maxCalls": 1}
    )
    client = PxWebClient(base_url="https://example.org/api/v1")
    assert client.cell_limit() == 100_000


@responses.activate
def test_v1_config_reads_max_cells():
    """This function checks that a v1 service's cap is its maxCells."""
    responses.add(
        responses.GET,
        "https://example.org/api/v1/en/?config",
        json={"maxValues": 5000, "maxCells": 100000},
    )
    assert PxWebClient(base_url="https://example.org/api/v1").cell_limit() == 100_000


@responses.activate
def test_v2_search(scb):
    """This function checks that v2 search pages /tables and returns ids, labels and folder paths."""
    add_json(
        "GET",
        f"{SCB}/tables",
        "scb_tables_cpi",
        match=[
            matchers.query_param_matcher(
                {"lang": "en", "pageSize": "3", "pageNumber": "1", "query": "cpi"}
            )
        ],
    )
    found = scb.search("cpi", limit=3)
    assert found["id"].tolist() == ["TAB6596", "TAB7052", "TAB6594"]
    assert found.loc[0, "path"] == "PR/PR0101/PR0101A"
    assert found.loc[0, "type"] == "table"
    assert found.loc[0, "updated"] == pd.Timestamp("2026-12-11T07:00:00Z")


@responses.activate
def test_v2_search_pages_until_the_limit(scb):
    """This function checks that further pages are read until the limit is reached."""
    first = load("scb_tables_cpi")
    second = load("scb_tables_cpi")
    second["page"]["pageNumber"] = 2
    add_json(
        "GET",
        f"{SCB}/tables",
        first,
        match=[matchers.query_param_matcher({"pageNumber": "1"}, strict_match=False)],
    )
    add_json(
        "GET",
        f"{SCB}/tables",
        second,
        match=[matchers.query_param_matcher({"pageNumber": "2"}, strict_match=False)],
    )
    found = scb.search("cpi", limit=5)
    assert len(found) == 5
    assert len(responses.calls) == 2


@responses.activate
def test_v2_browse_filters_by_folder(scb):
    """This function checks that v2 browse lists every table and keeps those under the folder."""
    payload = load("scb_tables_cpi")
    payload["page"]["totalPages"] = 1
    add_json("GET", f"{SCB}/tables", payload)
    assert len(scb.browse()) == 3
    under = scb.browse("pr0101c")
    assert under["id"].tolist() == ["TAB6594"]
    assert list(under.columns) == ["id", "type", "label", "updated", "path"]


def _catalogue(request):
    """
    This function answers ``/tables`` like PxWebApi 2: discontinued tables only on request.

    Args:
        request: The request.

    Returns:
        The status, headers and body: two current and three discontinued
        made-up tables, two on a page.
    """
    asked = {k: v[0] for k, v in parse_qs(urlsplit(request.url).query).items()}
    closed = asked.get("includeDiscontinued") == "true"
    tables = [
        {
            "id": f"TAB{n}",
            "label": f"Table {n}",
            "paths": [[{"id": "PR0101" if n % 2 else "AM0101"}]],
            # Sent only when true.
            **({"discontinued": True} if n > 2 else {}),
        }
        for n in range(1, 6 if closed else 3)
    ]
    number = int(asked["pageNumber"])
    page = {"pageNumber": number, "totalPages": -(-len(tables) // 2)}
    body = {"tables": tables[2 * number - 2 : 2 * number], "page": page}
    return 200, {"Content-Type": "application/json"}, json.dumps(body)


@responses.activate
def test_v2_discontinued_tables_are_listed_on_request(scb, sleeps):
    """This function checks that include_discontinued adds the closed tables and marks them."""
    responses.add_callback("GET", f"{SCB}/tables", _catalogue)
    assert scb.browse("PR0101")["id"].tolist() == ["TAB1"]
    assert "discontinued" not in scb.search("table").columns
    assert len(responses.calls) == 2
    under = scb.browse("PR0101", include_discontinued=True)
    assert under["id"].tolist() == ["TAB1", "TAB3", "TAB5"]
    assert under["discontinued"].tolist() == [False, True, True]
    assert under["discontinued"].dtype == bool
    # Three pages, one request each, all of them through the throttle.
    assert len(responses.calls) == 5
    assert sum(sleeps) == pytest.approx(4)
    found = scb.search("table", limit=3, include_discontinued=True)
    assert found["id"].tolist() == ["TAB1", "TAB2", "TAB3"]
    assert found["discontinued"].tolist() == [False, False, True]


def test_v1_has_no_list_of_discontinued_tables(statfin):
    """This function checks that a v1 client refuses include_discontinued instead of ignoring it."""
    with pytest.raises(PxWebError, match="include_discontinued needs PxWeb API v2"):
        statfin.browse("khi", include_discontinued=True)
    with pytest.raises(PxWebError, match="include_discontinued needs PxWeb API v2"):
        statfin.search("consumer", include_discontinued=True)


def test_search_rejects_bad_limit(scb):
    """This function checks that the limit must be positive."""
    with pytest.raises(ValueError, match="limit must be positive"):
        scb.search("x", limit=0)


@responses.activate
def test_v2_variables_and_values(scb):
    """This function checks that variables and values come from the JSON-stat metadata."""
    add_json(
        "GET",
        SCB_META,
        "scb_metadata_TAB6596",
        match=[matchers.query_param_matcher({"lang": "en"})],
    )
    variables = scb.variables("TAB6596")
    assert variables["code"].tolist() == ["ContentsCode", "Tid"]
    assert variables["time"].tolist() == [False, True]
    assert variables["n_values"].tolist() == [4, 6]
    values = scb.values("TAB6596", "observations")
    assert values.loc[0, "label"] == "CPI, fixed index numbers"


@responses.activate
def test_v2_data(scb):
    """This function checks that v2 data is one POST with the resolved selection; tidy has labels."""
    add_json("GET", SCB_META, "scb_metadata_TAB6596")
    add_json(
        "POST",
        SCB_DATA,
        "scb_data_TAB6596",
        match=[
            matchers.query_param_matcher({"lang": "en", "outputFormat": "json-stat2"})
        ],
    )
    tidy = scb.data(
        "TAB6596", {"ContentsCode": ["00000808", "Annual changes"], "Tid": "top(3)"}
    )
    assert body_of(1) == {
        "selection": [
            {"variableCode": "ContentsCode", "valueCodes": ["00000808", "00000804"]},
            {"variableCode": "Tid", "valueCodes": ["2026M09", "2026M10", "2026M11"]},
        ]
    }
    assert len(tidy) == 6
    assert tidy.columns.tolist()[:4] == [
        "date",
        "period",
        "ContentsCode",
        "ContentsCode_label",
    ]
    assert tidy.loc[
        tidy["period"].eq("2026M11") & tidy["ContentsCode"].eq("00000808"), "value"
    ].item() == pytest.approx(126.7)


@responses.activate
def test_v2_data_wide_and_polars(scb):
    """This function checks that wide=True pivots by label; as_polars returns polars."""
    add_json("GET", SCB_META, "scb_metadata_TAB6596")
    add_json("POST", SCB_DATA, "scb_data_TAB6596")
    add_json("GET", SCB_META, "scb_metadata_TAB6596")
    add_json("POST", SCB_DATA, "scb_data_TAB6596")
    selection = {"ContentsCode": "00000808,00000804", "Tid": "top(3)"}
    wide = scb.data("TAB6596", selection, wide=True)
    assert list(wide.columns) == [
        "date",
        "period",
        "Annual changes",
        "CPI, fixed index numbers",
    ]
    frame = scb.data("TAB6596", selection, as_polars=True)
    assert frame.shape == (6, 7)


@responses.activate
def test_data_is_split_into_chunks(caplog):
    """This function checks that a query over the cap is split along time; the chunks are joined."""
    client = PxWebClient("scb", max_cells=4)
    add_json("GET", SCB_META, "scb_metadata_TAB6596")
    first = load("scb_data_TAB6596")
    add_json("POST", SCB_DATA, first)
    add_json("POST", SCB_DATA, first)
    with caplog.at_level(logging.INFO, logger="pxweb"):
        tidy = client.data(
            "TAB6596", {"ContentsCode": "00000808,00000804", "Tid": "top(3)"}
        )
    assert [b["selection"][1]["valueCodes"] for b in (body_of(1), body_of(2))] == [
        ["2026M09", "2026M10"],
        ["2026M11"],
    ]
    assert len(tidy) == 12  # the mock answers the same dataset twice
    assert "6 cells over the cap of 4; 2 requests" in caplog.text


@responses.activate
def test_unknown_value_fails_before_data(scb):
    """This function checks that a bad value is caught locally; no data request is sent."""
    add_json("GET", SCB_META, "scb_metadata_TAB6596")
    with pytest.raises(ValueError, match="no value '1999M01'"):
        scb.data("TAB6596", {"Tid": "1999M01"})
    assert len(responses.calls) == 1


@responses.activate
def test_save(scb, tmp_path):
    """This function checks that save() writes the data by extension."""
    add_json("GET", SCB_META, "scb_metadata_TAB6596")
    add_json("POST", SCB_DATA, "scb_data_TAB6596")
    path = scb.save(tmp_path / "cpi.csv", "TAB6596", {"Tid": "top(3)"})
    assert pd.read_csv(path).shape == (6, 7)


def test_v1_only_calls(scb):
    """This function checks that databases() is a v1 call."""
    with pytest.raises(PxWebError, match="needs PxWeb API v1"):
        scb.databases()


# -- v1: Statistics Finland and Statistics Iceland ------------------------------


@responses.activate
def test_v1_config(statfin):
    """This function checks that v1 configuration comes from ?config under the language."""
    responses.add(
        responses.GET,
        f"{STATFIN}/en/?config",
        json=load("statfin_config"),
        match=[matchers.query_string_matcher("config")],
    )
    assert statfin.config()["maxCalls"] == 40


@responses.activate
def test_v1_databases(hagstofa):
    """This function checks that the databases of a v1 service are listed from the language root."""
    add_json("GET", f"{HAGSTOFA}/en/", "hagstofa_databases")
    dbs = hagstofa.databases()
    assert dbs["database"].tolist()[:2] == ["Atvinnuvegir", "Efnahagur"]


@responses.activate
def test_v1_browse(statfin):
    """This function checks that v1 browse lists a level; ids are paths to pass on."""
    add_json("GET", f"{STATFIN}/en/StatFin/khi/", "statfin_level_khi")
    level = statfin.browse("khi")
    assert level["id"].tolist()[0] == "khi/11xc.px"
    assert level["type"].unique().tolist() == ["table"]
    responses.add(
        responses.GET,
        f"{STATFIN}/en/StatFin/",
        json=[{"id": "khi", "type": "l", "text": "Consumer price index"}],
    )
    top = statfin.browse()
    assert top.loc[0, "id"] == "khi"
    assert top.loc[0, "type"] == "folder"
    assert pd.isna(top.loc[0, "updated"])


@responses.activate
def test_v1_browse_lists_the_databases(hagstofa):
    """This function checks that browse without a database lists the databases as folders to pass on."""
    add_json("GET", f"{HAGSTOFA}/en/", "hagstofa_databases")
    top = hagstofa.browse()
    assert top["id"].tolist()[:2] == ["Atvinnuvegir", "Efnahagur"]
    assert top["label"].tolist()[:2] == ["Atvinnuvegir", "Efnahagur"]
    assert top["type"].unique().tolist() == ["folder"]
    add_json(
        "GET",
        f"{HAGSTOFA}/en/Efnahagur/",
        [{"id": "visitolur", "type": "l", "text": "Prices"}],
    )
    assert hagstofa.browse(top.loc[1, "id"])["id"].tolist() == ["Efnahagur/visitolur"]


@responses.activate
def test_v1_search(statfin):
    """This function checks that v1 search asks the database root, without a trailing slash."""
    add_json(
        "GET",
        f"{STATFIN}/en/StatFin",
        "statfin_search_consumer",
        match=[matchers.query_param_matcher({"query": "consumer"})],
    )
    found = statfin.search("consumer", limit=2)
    assert found["id"].tolist() == ["ehi/12gd.px", "ehi/13rb.px"]
    assert found.loc[0, "path"] == "ehi"


def test_v1_search_needs_a_database(hagstofa):
    """This function checks that searching a v1 service needs a database."""
    with pytest.raises(ValueError, match="needs a database"):
        hagstofa.search("price")


@responses.activate
def test_v1_data(statfin):
    """This function checks that v1 data is a POST of a json-stat2 query to the table."""
    add_json("GET", STATFIN_TABLE, "statfin_metadata_11xs")
    add_json("POST", STATFIN_TABLE, "statfin_data_11xs")
    tidy = statfin.data("khi/11xs.px", {"time": ["2026M08", "2026M09", "2026M10"]})
    assert body_of(1) == {
        "query": [
            {
                "code": "timeperiod_m",
                "selection": {
                    "filter": "item",
                    "values": ["2026M08", "2026M09", "2026M10"],
                },
            },
            {
                "code": "contentscode",
                "selection": {
                    "filter": "item",
                    "values": [
                        f"ip_0_{y}"
                        for y in (
                            1972,
                            1977,
                            1981,
                            1985,
                            1990,
                            1995,
                            2000,
                            2005,
                            2010,
                            2015,
                            2025,
                        )
                    ],
                },
            },
        ],
        "response": {"format": "json-stat2"},
    }
    assert len(tidy) == 33
    assert tidy["date"].min() == pd.Timestamp("2026-08-01")


@responses.activate
def test_v1_data_without_default_database(hagstofa):
    """This function checks that without a database, the table path starts with it."""
    table = f"{HAGSTOFA}/en/Efnahagur/visitolur/1_vnv/1_vnv/VIS01000.px"
    add_json("GET", table, "hagstofa_metadata_vis01000")
    add_json("POST", table, "hagstofa_data_vis01000")
    wide = hagstofa.data(
        "Efnahagur/visitolur/1_vnv/1_vnv/VIS01000.px",
        {"Month": "top(2)", "Index": "CPI", "Item": "index,change_A"},
        wide=True,
    )
    assert wide["period"].tolist() == ["2026M10", "2026M11"]
    assert wide["Consumer price index | Index"].tolist() == [700.4, 696.6]


# -- errors, retries and challenges --------------------------------------------


@responses.activate
def test_v2_problem_json(scb):
    """This function checks that a v2 error carries the Problem JSON title and detail."""
    add_json(
        "GET",
        f"{SCB}/tables/NOPE/metadata",
        {"type": "x", "title": "Non-existent table", "status": 404, "detail": "NOPE"},
        status=404,
    )
    with pytest.raises(
        PxWebHTTPError, match=r"\[404\]: Non-existent table: NOPE"
    ) as info:
        scb.metadata("NOPE")
    assert info.value.status_code == 404
    assert info.value.detail == "Non-existent table: NOPE"


@responses.activate
def test_v1_text_error(statfin):
    """This function checks that a v1 error is a short text (served as HTML), kept as the detail."""
    responses.add(
        responses.POST,
        STATFIN_TABLE,
        body="Bad Request",
        status=400,
        content_type="text/html",
    )
    with pytest.raises(PxWebHTTPError, match="Bad Request"):
        statfin._fetch("khi/11xs.px", {"x": ["1"]})


@responses.activate
def test_v1_forbidden_is_explained(statfin):
    """This function checks that a bare 403 hints at the cell cap."""
    responses.add(responses.POST, STATFIN_TABLE, body="", status=403)
    with pytest.raises(PxWebHTTPError, match="cell cap"):
        statfin._fetch("khi/11xs.px", {"x": ["1"]})


@responses.activate
def test_html_page_is_a_challenge(scb):
    """This function checks that a 200 with an HTML page is refused, not parsed."""
    responses.add(
        responses.GET,
        f"{SCB}/config",
        body="<html><body>Hi</body></html>",
        content_type="text/html",
    )
    with pytest.raises(BotChallengeError, match="bot challenge") as info:
        scb.config()
    assert info.value.status_code == 200


@responses.activate
def test_captcha_error_page_is_a_challenge(scb):
    """This function checks that an error page that mentions a CAPTCHA is a challenge."""
    responses.add(
        responses.GET,
        f"{SCB}/config",
        body="<!DOCTYPE html><title>Please complete the CAPTCHA</title>",
        status=403,
    )
    with pytest.raises(BotChallengeError):
        scb.config()


@responses.activate
def test_success_that_is_not_json(scb):
    """This function checks that a success answer that is not JSON is an error."""
    responses.add(
        responses.GET, f"{SCB}/config", body="nope", content_type="application/json"
    )
    with pytest.raises(PxWebError, match="not JSON"):
        scb.config()


@responses.activate
def test_retries_on_503(scb, sleeps):
    """This function checks that a 503 is retried after the Retry-After wait."""
    responses.add(
        responses.GET, f"{SCB}/config", status=503, headers={"Retry-After": "7"}
    )
    add_json("GET", f"{SCB}/config", "scb_config")
    assert scb.config()["maxDataCells"] == 150_000
    assert 7.0 in sleeps


@responses.activate
def test_gives_up_after_the_retries(scb):
    """This function checks that the last error answer is raised once the retries are used up."""
    for _ in range(5):
        responses.add(
            responses.GET, f"{SCB}/config", status=500, json={"title": "boom"}
        )
    with pytest.raises(PxWebHTTPError, match=r"\[500\]: boom"):
        scb.config()
    assert len(responses.calls) == 5


@responses.activate
def test_long_retry_after_is_not_waited(scb):
    """This function checks that a Retry-After over the policy's cap ends the retries at once."""
    responses.add(
        responses.GET, f"{SCB}/config", status=429, headers={"Retry-After": "9999"}
    )
    with pytest.raises(PxWebHTTPError, match="429"):
        scb.config()
    assert len(responses.calls) == 1


@responses.activate
def test_connection_errors_are_retried(scb):
    """This function checks that a dropped connection is retried."""
    responses.add(
        responses.GET, f"{SCB}/config", body=requests.ConnectionError("reset")
    )
    add_json("GET", f"{SCB}/config", "scb_config")
    assert scb.config()["apiVersion"] == "2.3.2"


@responses.activate
def test_certificate_errors_are_not_retried(scb):
    """This function checks that a failed certificate check cannot heal and is raised at once."""
    responses.add(
        responses.GET, f"{SCB}/config", body=requests.exceptions.SSLError("bad cert")
    )
    with pytest.raises(requests.exceptions.SSLError):
        scb.config()
    assert len(responses.calls) == 1


@responses.activate
def test_requests_are_throttled(scb, sleeps):
    """This function checks that requests to one host keep to the preset's rate."""
    add_json("GET", f"{SCB}/config", "scb_config")
    add_json("GET", f"{SCB}/config", "scb_config")
    scb.config()
    scb._config = None
    scb.config()
    assert sleeps
    assert max(sleeps) <= 1.0


@responses.activate
def test_retry_warning_names_the_url(scb, caplog):
    """This function checks that a retry is logged at WARNING in the client's words, before its wait."""
    responses.add(responses.GET, f"{SCB}/config", status=502)
    add_json("GET", f"{SCB}/config", "scb_config")
    with caplog.at_level(logging.WARNING, logger="pxweb"):
        scb.config()
    assert [r.getMessage() for r in caplog.records] == [
        f"HTTP 502 for {SCB}/config; retrying in 1.0s (attempt 2 of 5)"
    ]


@responses.activate
def test_connection_retry_warning_names_the_error(scb, caplog):
    """This function checks that a retried transport error is named by its class."""
    responses.add(
        responses.GET, f"{SCB}/config", body=requests.ConnectionError("reset")
    )
    add_json("GET", f"{SCB}/config", "scb_config")
    with caplog.at_level(logging.WARNING, logger="pxweb"):
        scb.config()
    assert caplog.records[0].getMessage() == (
        f"ConnectionError for {SCB}/config; retrying in 1.0s (attempt 2 of 5)"
    )


@responses.activate
def test_long_retry_after_is_not_logged(scb, caplog):
    """This function checks that a Retry-After over the cap ends the retries without a warning."""
    responses.add(
        responses.GET, f"{SCB}/config", status=429, headers={"Retry-After": "9999"}
    )
    with caplog.at_level(logging.DEBUG, logger="pxweb"), pytest.raises(PxWebHTTPError):
        scb.config()
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


@responses.activate
def test_each_answer_is_logged_with_method_and_url(statfin, caplog):
    """This function checks that each answer is one DEBUG line: status, method, URL and time."""
    add_json("POST", STATFIN_TABLE, {"value": []})
    with caplog.at_level(logging.DEBUG, logger="pxweb"):
        statfin._json("POST", STATFIN_TABLE, body={"query": []})
    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 1
    assert messages[0].startswith(f"HTTP 200 for POST {STATFIN_TABLE} in ")


@responses.activate
def test_broken_chunked_answers_are_not_retried(scb):
    """This function checks that a ChunkedEncodingError is raised at once, as before."""
    responses.add(
        responses.GET,
        f"{SCB}/config",
        body=requests.exceptions.ChunkedEncodingError("broken"),
    )
    with pytest.raises(requests.exceptions.ChunkedEncodingError):
        scb.config()
    assert len(responses.calls) == 1


@responses.activate
def test_timeouts_are_retried(scb):
    """This function checks that a timeout is retried like a dropped connection."""
    responses.add(responses.GET, f"{SCB}/config", body=requests.ReadTimeout("slow"))
    add_json("GET", f"{SCB}/config", "scb_config")
    assert scb.config()["apiVersion"] == "2.3.2"
    assert len(responses.calls) == 2


@responses.activate
def test_connect_timeouts_are_retried(scb):
    """This function checks that a connect timeout (a ConnectionError and a Timeout) is retried."""
    responses.add(
        responses.GET, f"{SCB}/config", body=requests.ConnectTimeout("no answer")
    )
    add_json("GET", f"{SCB}/config", "scb_config")
    assert scb.config()["apiVersion"] == "2.3.2"
    assert len(responses.calls) == 2


@responses.activate
def test_ssl_errors_are_not_retried_whatever_the_subclass(scb):
    """This function checks that any SSLError is raised at once, though it is a ConnectionError too."""

    class _HandshakeError(requests.exceptions.SSLError):
        """This class is an SSL error of a kind the retry rules do not name."""

    responses.add(responses.GET, f"{SCB}/config", body=_HandshakeError("reset"))
    with pytest.raises(requests.exceptions.SSLError):
        scb.config()
    assert len(responses.calls) == 1


@responses.activate
def test_user_agent_replaces_a_sessions_own():
    """This function checks that the client's User-Agent is sent even through a session with its own."""
    add_json("GET", f"{SCB}/config", "scb_config")
    session = requests.Session()
    session.headers["User-Agent"] = "caller-agent/1.0"
    with PxWebClient("scb", session=session) as client:
        client.config()
        expected = client.user_agent
    assert responses.calls[0].request.headers["User-Agent"] == expected
    assert f"pxweb-api-client/{pxweb.__version__}" in expected
    assert session.headers["User-Agent"] == "caller-agent/1.0"


def test_repr_shows_the_service():
    """This function checks that ``repr`` names the API version, the URL, the database and the language."""
    client = PxWebClient("statfin", lang="sv")
    assert repr(client) == (
        f"PxWebClient(api='v1', base_url='{STATFIN}', database='StatFin', lang='sv')"
    )


def test_throttle_is_shared_per_host_and_port():
    """This function checks that the throttle's key is the base URL's host and port."""
    client = PxWebClient(base_url="https://PX.example.org:8443/api/v1")
    assert client._throttle_key() == "PX.example.org:8443"
    assert PxWebClient(base_url="/api/v1")._throttle_key() == "/api/v1"


def test_caller_session_is_left_open():
    """This function checks that close() leaves a caller's session open."""
    session = FakeSession()
    PxWebClient("scb", session=session).close()
    assert not session.closed
