"""Detached H.15 reserve reader for daily nominal U.S. Treasury CMT only.
No network, mutation, FRED identity assumption, publication-time inference or authority.
Caller supplies independently captured HTTPS custody; this reader validates its shape
and digest binding, not the authenticity of caller-supplied receipt metadata.
"""
import hashlib
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

URL = "https://www.federalreserve.gov/releases/h15/data/FRB_h15_xml.zip"
MSG = "{http://www.SDMX.org/resources/SDMXML/schemas/v1_0/message}"
FRB = "{http://www.federalreserve.gov/structure/compact/common}"
SER = "{http://www.federalreserve.gov/structure/compact/H15_H15}Series"
SERIES = {"RIFLGFCY02_N.B": ("DGS2", "Y2"), "RIFLGFCY10_N.B": ("DGS10", "Y10")}
UTC = timezone.utc

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

def parse_clock(value):
    require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", value), "INVALID_UTC_CLOCK")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))

def rate(value):
    require(isinstance(value, str) and re.fullmatch(r"-?\d{1,3}(?:\.\d{1,8})?", value), "INVALID_PERCENT_RATE")
    return Decimal(value)

def parse_release(xml):
    # This release has no DOCTYPE; reject declarations and non-UTF8 XML before parsing.
    require(xml.startswith(b'<?xml version="1.0" encoding="UTF-8"') and b"\0" not in xml
            and not re.search(br"<!\s*(?:DOCTYPE|ENTITY)", xml, re.I), "UNSAFE_OR_UNKNOWN_XML")
    stack, rows, series_seen, meta = [], {}, set(), {}
    selected = None
    h15_datasets = 0
    for event, elem in ET.iterparse(io.BytesIO(xml), events=("start","end")):
        if event == "start":
            stack.append(elem)
            if len(stack) == 1:
                require(elem.tag == MSG+"MessageGroup", "WRONG_RELEASE_ROOT")
            if elem.tag == FRB+"DataSet" and elem.get("id") == "H15":
                h15_datasets += 1
            if elem.tag == SER and elem.get("SERIES_NAME") in SERIES:
                key = elem.get("SERIES_NAME")
                symbol, maturity = SERIES[key]
                require(len(stack) == 3 and stack[-2].tag == FRB+"DataSet"
                        and stack[-2].get("id") == "H15", "SERIES_OUTSIDE_H15")
                require(key not in series_seen, "DUPLICATE_SERIES")
                require(all(elem.get(k) == v for k,v in {
                    "FREQ":"9","INSTRUMENT":"TCMNOM","MATURITY":maturity,
                    "CURRENCY":"NA","UNIT":"Percent:_Per_Year","UNIT_MULT":"1"}.items()), "WRONG_SERIES_CONVENTION")
                series_seen.add(key)
                selected = (elem, symbol)
                rows[symbol] = {}
            continue
        if len(stack) == 3 and stack[-2].tag == MSG+"Header" and elem.tag in (MSG+"ID", MSG+"Test", MSG+"Prepared", MSG+"Sender"):
            require(elem.tag not in meta, "DUPLICATE_RELEASE_METADATA")
            meta[elem.tag] = elem.get("id") if elem.tag == MSG+"Sender" else (elem.text or "").strip()
        if selected and elem.tag == FRB+"Obs":
            require(stack[-2] is selected[0], "INVALID_OBSERVATION_PARENT")
            values = rows[selected[1]]
            raw = elem.get("TIME_PERIOD","")
            require(re.fullmatch(r"\d{4}-\d\d-\d\d", raw), "INVALID_OBSERVATION_DATE")
            key = date.fromisoformat(raw)
            require(key not in values, "DUPLICATE_OBSERVATION_DATE")
            status = elem.get("OBS_STATUS")
            if status == "A":
                require(key.weekday() < 5, "NON_BUSINESS_DAY_VALUE")
                values[key] = rate(elem.get("OBS_VALUE"))
            else:
                values[key] = None
        if selected and elem is selected[0]:
            selected = None
        stack.pop()
        if stack:
            stack[-1].remove(elem)
        elem.clear()
    require(h15_datasets == 1 and series_seen == SERIES.keys(), "MISSING_OR_AMBIGUOUS_NOMINAL_RELEASE")
    require(meta.get(MSG+"ID") == "H15" and meta.get(MSG+"Test") == "false" and meta.get(MSG+"Sender") == "FRB", "WRONG_PUBLISHER")
    stamp = meta.get(MSG+"Prepared","")
    require(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d",stamp), "MISSING_PUBLISHER_PREPARED")
    return datetime.fromisoformat(stamp).date(), stamp, rows

def assess(archive_bytes, receipt, cutoff_utc, expected_observation_date, overlap=None):
    """Raise a reason on rejection. Optional overlap = exact matching prior DGS
    values {observation_date, DGS2, DGS10}; caller owns independent FRED custody.
    Result is a research-only reserve proof and never an input to canonical consumers.
    """
    cutoff = parse_clock(cutoff_utc)
    received = parse_clock(receipt.get("received_at_utc"))
    require(receipt.get("source_url") == URL and type(receipt.get("http_status")) is int
            and receipt["http_status"] == 200 and receipt.get("final_url") == URL, "WRONG_HTTP_CUSTODY")
    require(received <= cutoff, "NOT_AVAILABLE_AT_CUTOFF")
    require(cutoff - received <= timedelta(hours=72), "STALE_RECEIPT")
    require(isinstance(archive_bytes, bytes) and 0 < len(archive_bytes) <= 16_000_000, "ARCHIVE_SIZE")
    archive_hash = hashlib.sha256(archive_bytes).hexdigest()
    require(receipt.get("sha256") == archive_hash, "ARCHIVE_HASH_MISMATCH")
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as z:
        members = z.infolist()
        require(len(members) <= 12 and len({m.filename for m in members}) == len(members), "ZIP_MEMBERS")
        info = z.getinfo("H15_data.xml")
        require(0 < info.file_size < 96_000_000 and not info.flag_bits & 1, "XML_MEMBER_SIZE_OR_FLAGS")
        xml = z.read(info)
    pub_day, prepared, rows = parse_release(xml)
    received_day = received.astimezone(ZoneInfo("America/New_York")).date()
    require(pub_day <= received_day, "PUBLISHER_DAY_AFTER_RECEIPT")
    cutoff_day = cutoff.astimezone(ZoneInfo("America/New_York")).date()
    require((cutoff_day - pub_day).days <= 3, "STALE_PUBLISHER_VINTAGE")
    require(all(rows.values()), "MISSING_NOMINAL_ROWS")
    latest = max(max(rows["DGS2"]), max(rows["DGS10"]))
    require(latest <= pub_day and (pub_day-latest).days <= 4, "OBSERVATION_STALE_OR_AFTER_RELEASE")
    require(latest == date.fromisoformat(expected_observation_date), "EXPECTED_OBSERVATION_DATE_MISMATCH")
    require(all(rows[s].get(latest) is not None for s in ("DGS2","DGS10")), "MISSING_CURRENT_PAIR")
    if overlap is not None:
        day = date.fromisoformat(overlap["observation_date"])
        require(day <= latest and all(rows[s].get(day) == rate(overlap.get(s)) for s in ("DGS2","DGS10")), "OVERLAP_MISMATCH_OR_MISSING")
    return {
        "contract":"H15_NOMINAL_YIELD_RESERVE_SHADOW_v1", "authority":"RESEARCH_ONLY_NO_EXECUTION",
        "canonical": False, "admit_to_live": False, "source_id":"FED_BOARD_H15_RESERVE",
        "source_url": URL, "archive_sha256":archive_hash, "xml_sha256":hashlib.sha256(xml).hexdigest(),
        "transport_receipt_at_utc": receipt["received_at_utc"], "publisher_prepared_date":pub_day.isoformat(), "publisher_release_date":None,
        "publisher_prepared_raw_no_zone":prepared, "publisher_publication_at_utc":None,
        "source_first_known_at_utc":None, "source_first_known_verified":False,
        "market_freshness":"NOT_ASSERTED", "observation_date_basis":"CALLER_REQUIRED_EXACT_OBSERVATION_DATE",
        "observation_date":latest.isoformat(), "unit":"PERCENT_PER_YEAR",
        "nominal_2y_pct":str(rows["DGS2"][latest]), "nominal_10y_pct":str(rows["DGS10"][latest]),
        "ten_minus_two_bp":str((rows["DGS10"][latest]-rows["DGS2"][latest])*100),
        "overlap_status":"VALUES_MATCHED_CUSTODY_EXTERNAL" if overlap is not None else "NOT_CHECKED"
    }


import argparse
import json
from pathlib import Path

def canonical_sidecar(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode()

def build_h15_annotation(archive, receipt, *, cutoff_utc, expected_date, anchor, anchor_sha256):
    """Build descriptive research artifact, with no Shadow Compass import or writes."""
    require(isinstance(anchor,dict) and hashlib.sha256(canonical_sidecar(anchor)).hexdigest()==anchor_sha256,
            "ANCHOR_DIGEST_MISMATCH")
    require(anchor.get("contract")=="DAILY_LIVE_ANCHOR_INDEX_v3"
            and anchor.get("capture_lane")=="LIVE_POINT_IN_TIME_ANCHOR"
            and anchor.get("canonical_data_ping") is False
            and anchor.get("authority")=="SHADOW_OBSERVATION_ONLY", "ANCHOR_SCOPE_INVALID")
    at=parse_clock(anchor.get("captured_at_utc"))
    require(at <= parse_clock(cutoff_utc), "ANCHOR_NOT_AVAILABLE_AT_CUTOFF")
    owner=[x for x in anchor.get("owners",[]) if x.get("owner_id")=="fred_macro"]
    c5=anchor.get("c5_vix_context") or {}
    evidence={k:v for k,v in c5.items() if k!="context_sha256"}
    require(len(owner)==1 and owner[0].get("status")=="FAIL"
            and owner[0].get("collector_exit_code")==2 and owner[0].get("file_count")==0
            and (anchor.get("market_metrics") or {}).get("macro")=={}
            and c5.get("status")=="UNAVAILABLE" and c5.get("reason")=="FRED_CAPTURE_FAILED"
            and c5.get("scoring_allowed") is False
            and hashlib.sha256(json.dumps(evidence, sort_keys=True, separators=(",",":"),allow_nan=False).encode()).hexdigest()==c5.get("context_sha256"),
            "NATIVE_FRED_FAILURE_NOT_VERIFIED")
    context=assess(archive, receipt, cutoff_utc, expected_date)
    return {
        "contract":"SHADOW_COMPASS_H15_DESCRIPTIVE_NOTE_v1", "status":"RESEARCH_ONLY",
        "scope":"NOMINAL_2Y_10Y_ONLY", "evaluation_cutoff_utc":cutoff_utc,
        "native_anchor":{"run_id":anchor["run_id"],"captured_at_utc":anchor["captured_at_utc"],
                         "canonical_json_sha256":anchor_sha256, "fred_status":"FAIL",
                         "macro_status":"UNAVAILABLE", "c5_status":"UNAVAILABLE"},
        "h15":context, "model_input":False, "scoring":False, "forecast":False, "portfolio_execution":False,
    }

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",required=True,type=Path)
    parser.add_argument("--receipt",required=True,type=Path)
    parser.add_argument("--anchor",required=True,type=Path)
    parser.add_argument("--anchor-sha256",required=True)
    parser.add_argument("--cutoff-utc",required=True)
    parser.add_argument("--expected-date",required=True)
    a=parser.parse_args()
    require(0<a.archive.stat().st_size<=16_000_000, "ARCHIVE_SIZE")
    result=build_h15_annotation(a.archive.read_bytes(), json.loads(a.receipt.read_text()),
        cutoff_utc=a.cutoff_utc,expected_date=a.expected_date,anchor=json.loads(a.anchor.read_text()),
        anchor_sha256=a.anchor_sha256)
    print(canonical_sidecar(result).decode(),end="")

if __name__=="__main__":
    main()
