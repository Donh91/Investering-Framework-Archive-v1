from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

CONTRACT = "SITUATION_ROOM_DAILY_OWNER_v1"
AUTHORITY = "RESEARCH_ONLY_NON_CANONICAL"
USER_AGENT = "InvesteringFramework-SituationRoomOwner/1.0 research-only"

KEYWORDS = (
    "crypto", "bitcoin", "ethereum", "digital asset", "stablecoin", "tokenized",
    "treasury buyback", "buyback", "liquidity", "fomc", "interest rate", "rates",
    "sanction", "cyber", "hack", "security breach", "geopolit", "tariff",
    "market structure", "clarity act", "securities law", "regulation crypto",
    "genius act", "bear market", "china stocks", "equity selloff",
    # National-election event phrases, not generic "house" or "vote" noise.
    "midterm", "congressional election", "election result", "election outcome",
    "senate majority", "senate control", "house majority", "house of representatives",
    "election night", "race called", "certified election",
)

SOURCES = (
    ("SITUATION_ROOM", "DISCOVERY_ONLY", "https://situationroom.space/briefings"),
    ("SEC", "PRIMARY", "https://www.sec.gov/newsroom/press-releases"),
    ("TREASURY", "PRIMARY", "https://home.treasury.gov/news/press-releases"),
    ("OCC", "PRIMARY", "https://www.occ.gov/news-events/index-news-events.html"),
    ("WHITE_HOUSE", "PRIMARY", "https://www.whitehouse.gov/news/"),
    ("CFTC", "PRIMARY", "https://www.cftc.gov/PressRoom/PressReleases"),
    ("FEDERAL_RESERVE", "PRIMARY", "https://www.federalreserve.gov/newsevents/pressreleases.htm"),
)

STOPWORDS = {
    "the", "a", "an", "and", "of", "to", "for", "on", "in", "with", "from",
    "press", "release", "statement", "announces", "announcement", "new", "proposed",
    "proposes", "meeting", "update", "federal", "u", "s", "us",
}

MONTH_DATE_RE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+(\d{1,2}),\s+(20\d{2})\b",
    re.I,
)
MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._anchor: list[str] = []
        self.title_parts: list[str] = []
        self._in_title = False
        self.meta: dict[str, str] = {}
        self.times: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k.lower(): (v or "") for k, v in attrs}
        if tag.lower() == "a":
            self._href = values.get("href")
            self._anchor = []
        elif tag.lower() == "title":
            self._in_title = True
        elif tag.lower() == "meta":
            key = values.get("property") or values.get("name")
            content = values.get("content")
            if key and content:
                self.meta[key.lower()] = content.strip()
        elif tag.lower() == "time" and values.get("datetime"):
            self.times.append(values["datetime"].strip())

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._href:
            text = " ".join("".join(self._anchor).split())
            self.links.append((self._href, text))
            self._href = None
            self._anchor = []
        elif tag.lower() == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._anchor.append(data)
        if self._in_title:
            self.title_parts.append(data)

    @property
    def title(self) -> str:
        return self.meta.get("og:title") or " ".join("".join(self.title_parts).split())


@dataclass
class FetchResult:
    url: str
    status: str
    http_status: int | None
    fetched_at_utc: str
    body: bytes
    error: str | None
    # The completion clock is the first demonstrably available byte clock.
    # Missing legacy completion timestamps remain PIT_UNKNOWN.
    retrieval_end_utc: str | None = None

    def receipt(self, source_id: str, role: str) -> dict:
        return {
            "source_id": source_id,
            "role": role,
            "url": self.url,
            "status": self.status,
            "http_status": self.http_status,
            "fetched_at_utc": self.fetched_at_utc,
            "retrieval_end_utc": self.retrieval_end_utc,
            "bytes": len(self.body),
            "sha256": hashlib.sha256(self.body).hexdigest() if self.body else None,
            "error_class": self.error,
        }


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def fetch(url: str, timeout: int = 15) -> FetchResult:
    stamp = utc_now()
    try:
        req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"})
        with urlopen(req, timeout=timeout) as response:
            body = response.read(2_000_000)
            return FetchResult(url, "PASS", getattr(response, "status", 200), stamp, body, None, utc_now())
    except Exception as exc:  # network/source failures are evidence states, never no-event
        return FetchResult(url, "FAIL", None, stamp, b"", type(exc).__name__, utc_now())


def parse_page(body: bytes) -> PageParser:
    parser = PageParser()
    parser.feed(body.decode("utf-8", errors="replace"))
    return parser


def relevant(text: str) -> bool:
    value = " ".join(text.lower().split())
    return any(keyword in value for keyword in KEYWORDS)


def normalize_published(raw: str | None) -> tuple[str | None, str]:
    if not raw:
        return None, "UNRESOLVED"
    value = raw.strip()
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"), "ASSUMED_UTC_FROM_SOURCE"
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), "TIMESTAMP"
    except ValueError:
        pass
    match = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})", value)
    if match:
        y, m, d = map(int, match.groups())
        return datetime(y, m, d, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"), "DATE_ONLY"
    match = MONTH_DATE_RE.search(value)
    if match:
        month_name, day, year = match.groups()
        month = MONTHS[month_name[:3].lower()]
        return datetime(int(year), month, int(day), tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"), "DATE_ONLY"
    return None, "UNRESOLVED"


def published_from_page(parser: PageParser, body: bytes) -> tuple[str | None, str]:
    for key in ("article:published_time", "date", "datepublished", "parsely-pub-date", "dc.date"):
        if key in parser.meta:
            value = normalize_published(parser.meta[key])
            if value[0]:
                return value
    for value in parser.times:
        normalized = normalize_published(value)
        if normalized[0]:
            return normalized
    text = body.decode("utf-8", errors="replace")
    for pattern in (
        r'"datePublished"\s*:\s*"([^"]+)"',
        r'"dateCreated"\s*:\s*"([^"]+)"',
    ):
        match = re.search(pattern, text, flags=re.I)
        if match:
            normalized = normalize_published(match.group(1))
            if normalized[0]:
                return normalized
    # Several primary public-sector pages expose a visible English publication date
    # without structured metadata. Parse only a full month/day/year token, never a year alone.
    normalized = normalize_published(text[:250_000])
    if normalized[0]:
        return normalized
    return None, "UNRESOLVED"


def family_key(title: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", title.lower())
    keep = sorted({t for t in tokens if len(t) > 2 and t not in STOPWORDS})[:18]
    basis = "|".join(keep) or title.lower().strip()
    return "EVF_" + hashlib.sha256(basis.encode()).hexdigest()[:16]


def classify(title: str, source_id: str) -> tuple[str, str, str, list[str]]:
    t = title.lower()
    if any(k in t for k in ("regulation crypto", "crypto asset", "digital asset", "clarity act", "genius act", "stablecoin", "tokenized")):
        return "STRUCTURAL", "REGULATORY_CATALYST", "WEEKS_TO_MONTHS", ["CATALYST_NEWS", "MACRO_RISK", "CRYPTO_POLICY"]
    if any(k in t for k in ("bear market", "china stocks", "equity selloff")):
        return "MARKET_RELEVANT", "EQUITY_RISK_SPILLOVER", "HOURS_TO_DAYS", ["CATALYST_NEWS", "MACRO_RISK", "BTC", "ETH", "LEVERAGE"]
    if any(k in t for k in ("midterm", "congressional election", "election result", "election outcome", "senate majority", "senate control", "house majority", "house of representatives", "election night", "race called", "certified election")):
        return "MARKET_RELEVANT", "US_ELECTION_POLICY_CONTEXT", "DAYS_TO_WEEKS", ["CATALYST_NEWS", "MACRO_RISK", "BTC", "ETH"]
    if "buyback" in t or (source_id == "TREASURY" and "liquidity" in t):
        return "SYSTEMIC", "MACRO_LIQUIDITY_POLICY", "DAYS_TO_MONTHS", ["MACRO_RISK", "LIQUIDITY", "BTC", "ETH"]
    if any(k in t for k in ("fomc", "interest rate", "rates", "monetary policy")):
        return "MARKET_RELEVANT", "MACRO_POLICY_CONTEXT", "DAYS_TO_WEEKS", ["MACRO_RISK", "LIQUIDITY", "BTC", "ETH"]
    if any(k in t for k in ("sanction", "geopolit", "tariff")):
        return "SYSTEMIC", "MACRO_OR_GEOPOLITICAL_SHOCK", "DAYS_TO_WEEKS", ["MACRO_RISK", "BTC", "ETH", "LEVERAGE"]
    if any(k in t for k in ("hack", "cyber", "security breach")):
        return "MARKET_RELEVANT", "SECURITY_EVENT", "HOURS_TO_DAYS", ["CATALYST_NEWS", "LEVERAGE", "RISK"]
    return "MARKET_RELEVANT", "GENERAL_MARKET_CATALYST", "HOURS_TO_DAYS", ["CATALYST_NEWS", "MACRO_RISK"]


def source_candidate_allowed(source_id: str, base_url: str, absolute: str) -> bool:
    parsed = urlparse(absolute)
    base = urlparse(base_url)
    if (parsed.scheme != "https" or not parsed.hostname or not base.hostname or
        parsed.hostname.lower().removeprefix("www.") != base.hostname.lower().removeprefix("www.")):
        return False
    path = parsed.path.rstrip("/")
    base_path = base.path.rstrip("/")
    if path == base_path:
        return False
    low = path.lower()
    if source_id == "SITUATION_ROOM":
        return low.startswith("/briefing/")
    if source_id == "SEC":
        return low.startswith("/newsroom/press-releases/")
    if source_id == "TREASURY":
        return low.startswith("/news/press-releases/")
    if source_id == "CFTC":
        return low.startswith("/pressroom/pressreleases/")
    if source_id == "OCC":
        return low.startswith(("/news-issuances/news-releases/", "/news-issuances/bulletins/"))
    if source_id == "FEDERAL_RESERVE":
        if not low.startswith("/newsevents/pressreleases/"):
            return False
        name = Path(parsed.path).name.lower()
        return re.fullmatch(r"20\d{2}-press-[a-z0-9-]+\.htm", name) is None
    if source_id == "WHITE_HOUSE":
        return low.startswith((
            "/articles/", "/fact-sheets/", "/remarks/", "/presidential-actions/",
            "/briefings-statements/", "/news/",
        ))
    # Synthetic/unknown sources used by deterministic tests retain same-host behavior.
    return True


def candidate_links(source_id: str, base_url: str, parser: PageParser) -> Iterable[tuple[str, str]]:
    seen: set[str] = set()
    host = urlparse(base_url).netloc
    for href, text in parser.links:
        absolute = urljoin(base_url, href)
        parsed = urlparse(absolute)
        if parsed.scheme not in {"http", "https"} or parsed.netloc != host:
            continue
        if not source_candidate_allowed(source_id, base_url, absolute):
            continue
        label = f"{text} {absolute}"
        if not relevant(label) or absolute in seen:
            continue
        seen.add(absolute)
        yield absolute, text


def observation_date(event_time: str | None) -> str | None:
    return event_time[:10] if event_time and len(event_time) >= 10 else None


def event_in_daily_discovery_window(event_time: str | None, precision: str, date_utc: str) -> bool:
    """Today's events, plus one prior UTC date only with a precise timestamp.

    This is discovery, NOT a historical predictive admission. Consumers must
    independently enforce first-known and completion clocks. DATE_ONLY cannot
    imply intraday availability of a prior-day event.
    """
    if not event_time or not observation_date(event_time):
        return False
    if observation_date(event_time) == date_utc:
        return True
    if precision != "TIMESTAMP":
        return False
    try:
        source_date = datetime.fromisoformat(event_time.replace("Z", "+00:00")).date()
        target_date = datetime.fromisoformat(date_utc).date()
    except (ValueError, TypeError, AttributeError):
        return False
    return (target_date - source_date).days == 1


def run(output_root: Path, date_utc: str, timeout: int = 15) -> dict:
    detection = utc_now()
    receipts: list[dict] = []
    events: list[dict] = []
    discoveries: list[dict] = []
    unresolved: list[dict] = []
    primary_pass = 0
    primary_total = sum(1 for _, role, _ in SOURCES if role == "PRIMARY")

    for source_id, role, landing_url in SOURCES:
        landing = fetch(landing_url, timeout=timeout)
        receipts.append(landing.receipt(source_id, role))
        if role == "PRIMARY" and landing.status == "PASS":
            primary_pass += 1
        if landing.status != "PASS":
            continue
        parser = parse_page(landing.body)
        for url, anchor in candidate_links(source_id, landing_url, parser):
            page = fetch(url, timeout=timeout)
            page_receipt = page.receipt(source_id, role)
            if page.status != "PASS":
                candidate = {
                    "source_id": source_id,
                    "source_role": role,
                    "url": url,
                    "title": anchor or url,
                    "event_time_utc": None,
                    "event_time_precision": "UNRESOLVED",
                    "detection_time_utc": detection,
                    "reason": "CANDIDATE_FETCH_FAILED",
                    "source_receipt": page_receipt,
                }
                if role == "DISCOVERY_ONLY":
                    candidate["verification_status"] = "DISCOVERY_FETCH_FAILED"
                    discoveries.append(candidate)
                else:
                    candidate["verification_status"] = "PRIMARY_CANDIDATE_FETCH_FAILED"
                    unresolved.append(candidate)
                continue
            detail = parse_page(page.body)
            title = detail.title or anchor or url
            if not relevant(title + " " + page.body[:100_000].decode("utf-8", errors="replace")):
                continue
            event_time, precision = published_from_page(detail, page.body)
            candidate = {
                "source_id": source_id,
                "source_role": role,
                "title": title,
                "url": url,
                "event_time_utc": event_time,
                "event_time_precision": precision,
                "detection_time_utc": detection,
                "source_receipt": page_receipt,
            }
            if role == "DISCOVERY_ONLY":
                candidate["verification_status"] = "DISCOVERY_UNVERIFIED"
                discoveries.append(candidate)
                continue
            if not event_time:
                candidate["verification_status"] = "EVENT_TIME_UNRESOLVED"
                unresolved.append(candidate)
                continue
            if not event_in_daily_discovery_window(event_time, precision, date_utc):
                continue
            classification, subtype, duration, lanes = classify(title, source_id)
            event_id = "EVT_" + hashlib.sha256(url.encode()).hexdigest()[:20]
            events.append({
                "event_id": event_id,
                "event_family_id": family_key(title),
                "title": title,
                "event_time_utc": event_time,
                "event_time_precision": precision,
                "detection_time_utc": detection,
                "classification": classification,
                "catalyst_subtype": subtype,
                "confidence": "HIGH_PRIMARY_SOURCE",
                "expected_duration": duration,
                "affected_framework_lanes": lanes,
                "verification_status": "PRIMARY_SOURCE_VERIFIED",
                "source_receipts": [page_receipt],
                "causal_authority": "NONE",
            })

    current_discoveries = [
        item for item in discoveries
        if item.get("verification_status") == "DISCOVERY_UNVERIFIED"
        and observation_date(item.get("event_time_utc")) == date_utc
    ]

    if primary_pass == 0:
        daily_result = "COLLECTOR_FAILURE"
    elif primary_pass < 3:
        daily_result = "UNKNOWN_DUE_TO_SOURCE_FAILURE"
    elif events:
        daily_result = "MATERIAL_CATALYSTS_FOUND"
    elif primary_pass < primary_total:
        daily_result = "UNKNOWN_DUE_TO_SOURCE_FAILURE"
    elif unresolved:
        daily_result = "REVIEW_REQUIRED_UNRESOLVED_CANDIDATES"
    elif current_discoveries:
        daily_result = "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY"
    else:
        daily_result = "NO_NEW_MATERIAL_CATALYST"

    result = {
        "contract": CONTRACT,
        "authority": AUTHORITY,
        "run_id": "SRDO_" + hashlib.sha256((date_utc + detection).encode()).hexdigest()[:16],
        "observation_date_utc": date_utc,
        "detection_time_utc": detection,
        "run_status": "PASS" if primary_pass == primary_total and daily_result in {"MATERIAL_CATALYSTS_FOUND", "NO_NEW_MATERIAL_CATALYST"} else "DEGRADED",
        "daily_result": daily_result,
        "source_coverage": {"primary_pass": primary_pass, "primary_total": primary_total, "receipts": receipts},
        "events": events,
        "unverified_discoveries": discoveries,
        "current_unverified_discoveries": current_discoveries,
        "unresolved_candidates": unresolved,
        "market_reaction_observations": [],
        "market_reaction_separate_from_event": True,
        "shared_row_tournament_eligible": False,
        "retroactive_candidate_eligibility": False,
        "canonical_effect": False,
        "market_state_effect": False,
        "portfolio_effect": False,
        "situation_room_role": "DISCOVERY_ONLY",
    }
    # Return the candidate before persistence: the static adapter applies its
    # final fail-closed checks and retrieval provenance before its single write.
    return result


def detection_time(result):
    try:
        value = datetime.fromisoformat(result["detection_time_utc"].replace("Z", "+00:00"))
        return value.astimezone(timezone.utc) if value.tzinfo is not None else None
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def is_static_dated_owner(result):
    retrieval = result.get("retrieval")
    return bool(
        isinstance(retrieval, dict)
        and retrieval.get("strategy") == "DETERMINISTIC_STATIC_DAILY_BRIEFING"
        and retrieval.get("dynamic_archive_shell_not_required") is True
        and isinstance(retrieval.get("situation_room_daily_url"), str)
        and "/briefing/" in retrieval.get("situation_room_daily_url", "")
    )


def retain_dated_record(previous, incoming):
    previous_static = is_static_dated_owner(previous)
    incoming_static = is_static_dated_owner(incoming)

    # The deterministic dated-briefing adapter is the authoritative daily writer.
    # Never let a generic same-day owner overwrite it, and never let an older
    # generic PASS suppress a fail-closed verdict from the authoritative route.
    if previous_static != incoming_static:
        return previous_static

    old_time, new_time = detection_time(previous), detection_time(incoming)
    if previous_static and incoming_static:
        return old_time is None or new_time is None or new_time <= old_time

    # Legacy/generic records retain the historical quality ordering only when
    # neither row is from the authoritative static route.
    if previous.get("run_status") == "PASS" and incoming.get("run_status") != "PASS":
        return True
    if previous.get("run_status") != "PASS" and incoming.get("run_status") == "PASS":
        return False
    return old_time is None or new_time is None or new_time <= old_time


def record_superseded(root, previous, incoming):
    digest = lambda obj: hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    receipt = {
        "contract": "SITUATION_ROOM_SUPERSEDED_ATTEMPT_v1",
        "observation_date_utc": incoming["observation_date_utc"],
        "existing_run_id": previous.get("run_id"), "incoming_run_id": incoming.get("run_id"),
        "existing_quality": previous.get("run_status"), "incoming_quality": incoming.get("run_status"),
        "existing_sha256": digest(previous), "incoming_sha256": digest(incoming),
        "reason": "LOWER_QUALITY" if previous.get("run_status") == "PASS" and incoming.get("run_status") != "PASS" else "NO_VALID_LATER_DETECTION",
    }
    path = root / "superseded" / (digest(receipt) + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")


def record_displaced(root, previous, incoming):
    digest = lambda obj: hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    receipt = {
        "contract": "SITUATION_ROOM_DISPLACED_RECORD_v1",
        "observation_date_utc": incoming["observation_date_utc"],
        "displaced_run_id": previous.get("run_id"),
        "replacement_run_id": incoming.get("run_id"),
        "displaced_sha256": digest(previous),
        "replacement_sha256": digest(incoming),
        "replacement_static_owner": is_static_dated_owner(incoming),
        "reason": (
            "AUTHORITATIVE_STATIC_OWNER_SUPERSEDED_GENERIC"
            if is_static_dated_owner(incoming) and not is_static_dated_owner(previous)
            else "LATER_AUTHORITATIVE_RECORD_SUPERSEDED_PRIOR"
        ),
    }
    path = root / "superseded" / (digest(receipt) + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")


def prospective_intake_for_verified_event(event: dict, result: dict) -> dict | None:
    """Source-first forward-test INTAKE, never a frozen B0/B1/B2 forecast.

    First local usable clock is the later of capture start and primary fetch
    completion. Provider publication and HTTP first delivery remain UNKNOWN.
    Incomplete provenance cannot create prospective candidate credit.
    """
    if (event.get("verification_status") != "PRIMARY_SOURCE_VERIFIED"
            or not event.get("event_id") or not event.get("event_family_id")):
        return None

    def parse_clock(value: object):
        if not isinstance(value, str) or not value.endswith("Z"):
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None

    detected = parse_clock(result.get("detection_time_utc"))
    event_detected = parse_clock(event.get("detection_time_utc"))
    if detected is None or event_detected is None or detected != event_detected:
        return None
    primary = [
        r for r in event.get("source_receipts", [])
        if isinstance(r, dict) and r.get("role") == "PRIMARY"
        and r.get("status") == "PASS" and r.get("sha256")
        and r.get("source_id") and r.get("url")
        and parse_clock(r.get("retrieval_end_utc")) is not None
    ]
    if not primary:
        return None
    # The earliest completed, independently source-backed primary receipt is
    # an owner clock, not proof of the provider's or consumer's first-known time.
    receipt = min(primary, key=lambda r: parse_clock(r["retrieval_end_utc"]))
    usable = max(detected, parse_clock(receipt["retrieval_end_utc"]))
    event_time = event.get("event_time_utc")
    if not isinstance(event_time, str) or not event_time:
        return None
    if event_time[:10] > usable.date().isoformat():
        return None
    if event.get("event_time_precision") == "TIMESTAMP":
        timestamp = parse_clock(event_time)
        if timestamp is None or timestamp > usable:
            return None
    if event.get("event_time_precision") not in {"TIMESTAMP", "DATE_ONLY"}:
        return None
    return {
        "contract": "NEWS_INTELLIGENCE_PROSPECTIVE_INTAKE_v1",
        "authority": "RESEARCH_ONLY_NON_CANONICAL",
        "kind": "FUTURE_FORWARD_CARD_FREEZE_CANDIDATE_ONLY",
        "event_id": event["event_id"],
        "event_family_id": event["event_family_id"],
        "source_run_id": result.get("run_id"),
        "observed_date_utc": result.get("observation_date_utc"),
        "event_time_utc": event_time,
        "event_time_precision": event.get("event_time_precision"),
        "detected_utc": result["detection_time_utc"],
        "primary_retrieval_end_utc": receipt["retrieval_end_utc"],
        "first_local_evidence_usable_utc": usable.isoformat().replace("+00:00", "Z"),
        "primary_source_id": receipt["source_id"],
        "primary_source_url": receipt["url"],
        "primary_source_sha256": receipt["sha256"],
        "provider_first_known_utc": "UNKNOWN",
        "first_http_delivery_utc": "UNKNOWN",
        "first_consumer_use_utc": "UNKNOWN",
        "B0_HEADLINE_POLARITY": None,
        "B1_VERIFIED_FACT_IMMEDIATE_REACTION": None,
        "B2_NEWS_EVIDENCE_CARD": None,
        "baseline_freeze_state": "UNSET_REQUIRES_FUTURE_TIMELY_FROZEN_CARD",
        "admitted_to_N50": False,
        "outcome_scoring_authorized": False,
        "official_compass_effect": False,
        "market_or_portfolio_effect": False,
        "horizons_after_frozen_T0": ["T+4H", "T+24H", "T+3D", "T+7D"],
    }


def _publication_digest(value: bytes | None) -> str | None:
    return None if value is None else hashlib.sha256(value).hexdigest()


def _publication_json(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _publication_read(path: Path) -> bytes | None:
    return path.read_bytes() if path.exists() else None


def _publication_replace(path: Path, content: bytes) -> None:
    """Atomic replacement and readback under the existing single-writer slot."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + path.name + ".owner-tmp")
    try:
        with temporary.open("wb") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temporary, path)
        if hasattr(os, "O_DIRECTORY"):
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        if path.read_bytes() != content:
            raise OSError("owner publication readback mismatch: " + path.name)
    finally:
        temporary.unlink(missing_ok=True)


def _publication_rows(content: bytes | None) -> list[dict]:
    if not content:
        return []
    if not content.endswith(b"\n"):
        raise ValueError("owner JSONL incomplete final row")
    rows = []
    for line in content.splitlines():
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError("owner JSONL non-object row")
        rows.append(row)
    return rows


def _publication_append(rows: list[dict]) -> bytes:
    return "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"
                   for row in rows).encode("utf-8")


NEWSFT_INTAKE_PATH = "03_DAILY_CAPTURE_LOGS/catalyst_overlay/situation_room/NEWSFT_PROSPECTIVE_INTAKE.jsonl"
NEWSFT_FORWARD_ROOT = "04_MARKET_LEARNING/external_research/news_intelligence/forward_rows"
NEWSFT_CONTRACT_PATH = "04_MARKET_LEARNING/external_research/news_intelligence/NEWS_INTELLIGENCE_FORWARD_TEST_v1.md"
NEWSFT_ABSTENTION_KIND = "OWNER_ABSTENTION_NO_ATTESTED_PRE_OUTCOME_FREEZE"
NEWSFT_BASELINE_KEYS = ("B0_HEADLINE_POLARITY", "B1_VERIFIED_FACT_IMMEDIATE_REACTION", "B2_NEWS_EVIDENCE_CARD")
NEWSFT_IDENTITY_KEYS = ("event_id", "event_family_id", "source_run_id", "primary_source_sha256",
                        "first_local_evidence_usable_utc")


def _newsft_clock(value: str) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z", value):
        raise ValueError("invalid NEWSFT UTC clock")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def _newsft_utc(value: datetime) -> str:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("NEWSFT clock requires timezone")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _newsft_earliest_possible_outcome(row: dict) -> datetime:
    # Conservative abstention boundary only. It is not a new freeze SLA,
    # an inferred T0, or proof that any market outcome has been inspected.
    if row.get("horizons_after_frozen_T0") != ["T+4H", "T+24H", "T+3D", "T+7D"]:
        raise ValueError("unsupported NEWSFT intake horizons")
    return _newsft_clock(row["first_local_evidence_usable_utc"]) + timedelta(hours=4)


def plan_newsft_abstentions(local_raw: bytes, main_raw: bytes | None,
                           terminal_families: set[str], frozen_families: set[str] | None,
                           as_of: datetime, main_sha: str) -> list[dict]:
    """Plan negative-only dispositions from an exact, complete native census.

    This pure planner does not authenticate its inputs. Only the original
    owner reconciler may invoke it with current native main readback. A
    supplied clock, proposal, or local Git commit never admits a forecast.
    """
    if (not isinstance(local_raw, bytes) or not isinstance(main_raw, bytes)
            or not local_raw.startswith(main_raw)
            or not isinstance(frozen_families, set)
            or not isinstance(terminal_families, set)
            or not isinstance(main_sha, str) or not re.fullmatch(r"[a-f0-9]{40}", main_sha)):
        raise ValueError("NEWSFT native intake/census unverified")
    _publication_rows(local_raw)
    recorded = _newsft_utc(as_of)
    as_of = _newsft_clock(recorded)
    source_rows = _publication_rows(main_raw)
    blob = hashlib.sha1(b"blob " + str(len(main_raw)).encode("ascii") + b"\x00" + main_raw).hexdigest()
    rows, seen = [], set()
    for index, row in enumerate(source_rows, 1):
        family = row.get("event_family_id")
        if (row.get("contract") != "NEWS_INTELLIGENCE_PROSPECTIVE_INTAKE_v1"
                or row.get("authority") != AUTHORITY
                or row.get("admitted_to_N50") is not False
                or row.get("outcome_scoring_authorized") is not False
                or any(not isinstance(row.get(k), str) or not row[k] for k in NEWSFT_IDENTITY_KEYS)
                or not re.fullmatch(r"[a-f0-9]{64}", row["primary_source_sha256"])
                or any(key not in row or row[key] is not None for key in NEWSFT_BASELINE_KEYS)
                or family in seen):
            raise ValueError("invalid or duplicate NEWSFT intake")
        seen.add(family)
        if family in terminal_families or family in frozen_families:
            continue
        due = _newsft_earliest_possible_outcome(row)
        if as_of < due:
            continue
        rows.append({
            **{key: row[key] for key in NEWSFT_IDENTITY_KEYS},
            "contract": "NEWSFT_INTAKE_TERMINAL_RECEIPT_v1",
            "authority": AUTHORITY,
            "original_intake_path": NEWSFT_INTAKE_PATH,
            "original_intake_git_blob_sha": blob,
            "original_intake_line": index,
            "adjudication_reference": NEWSFT_CONTRACT_PATH,
            "adjudication_kind": NEWSFT_ABSTENTION_KIND,
            "census_main_sha": main_sha,
            "recorded_utc": recorded,
            "earliest_possible_outcome_utc": _newsft_utc(due),
            "status": "ABSTAINED",
            "reason": "No matching frozen card in verified native main census; earliest possible outcome window elapsed. No T0 or timely review inferred.",
            "outcome_retrieval_performed": False,
            "outcome_scoring_authorized": False,
            "admitted_to_N50": False,
            "official_compass_effect": False,
            "market_or_portfolio_effect": False,
        })
    return rows


def _newsft_automatic_receipt_valid(record: dict, source: dict) -> bool:
    try:
        return (record.get("adjudication_kind") == NEWSFT_ABSTENTION_KIND
                and record.get("adjudication_reference") == NEWSFT_CONTRACT_PATH
                and record.get("status") == "ABSTAINED"
                and isinstance(record.get("census_main_sha"), str)
                and re.fullmatch(r"[a-f0-9]{40}", record["census_main_sha"]) is not None
                and _newsft_clock(record["earliest_possible_outcome_utc"]) ==
                    _newsft_earliest_possible_outcome(source)
                and _newsft_clock(record["recorded_utc"]) >=
                    _newsft_earliest_possible_outcome(source))
    except (KeyError, TypeError, ValueError):
        return False


def _newsft_native_census(repo_root: Path) -> tuple[str, bytes, set[str], bytes]:
    """Untimed native main custody only, not pre-outcome scientific admission."""
    from scripts.experiments.source_git_anchor import AcceptedMainSource, _git

    anchor = AcceptedMainSource(repo_root)
    head = anchor._main()
    main_raw = _git(repo_root, "show", f"{head}:{NEWSFT_INTAKE_PATH}")
    terminal_path = str(Path(NEWSFT_INTAKE_PATH).with_name("NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"))
    terminal_entry = _git(repo_root, "--literal-pathspecs", "ls-tree", "-z", head, "--", terminal_path)
    if terminal_entry:
        if not re.fullmatch(rb"100(?:644|755) blob [a-f0-9]{40}\t" +
                            re.escape(terminal_path.encode("ascii")) + rb"\x00", terminal_entry):
            raise ValueError("invalid native NEWSFT terminal registry")
        main_terminal = _git(repo_root, "show", f"{head}:{terminal_path}")
        _publication_rows(main_terminal)
    else:
        main_terminal = b""
    entries = _git(repo_root, "--literal-pathspecs", "ls-tree", "-r", "-z", head,
                   "--", NEWSFT_FORWARD_ROOT).split(b"\x00")
    remote_paths, families = set(), set()
    for entry in entries:
        if not entry:
            continue
        match = re.fullmatch(rb"100(?:644|755) blob [a-f0-9]{40}\t([A-Za-z0-9_./-]+\.json)", entry)
        if match is None:
            raise ValueError("unrecognized NEWSFT forward registry entry")
        name = match.group(1).decode("ascii")
        if not name.startswith(NEWSFT_FORWARD_ROOT + "/") or ".." in Path(name).parts:
            raise ValueError("invalid NEWSFT forward registry path")
        if name in remote_paths:
            raise ValueError("duplicate NEWSFT forward registry path")
        remote_paths.add(name)
        raw = _git(repo_root, "show", f"{head}:{name}")
        local = repo_root / name
        if local.is_symlink() or local.resolve() != local or not local.is_file() or local.read_bytes() != raw:
            raise ValueError("NEWSFT forward registry local/main mismatch")
        row = json.loads(raw)
        if not isinstance(row, dict) or row.get("contract") != "NEWS_EVIDENCE_CARD_v1":
            raise ValueError("unrecognized NEWSFT card")
        if (name == NEWSFT_FORWARD_ROOT + "/2026/10/NEWSFT-20261007-001.json"
                and row.get("row_id") == "NEWSFT-20261007-001"):
            continue  # Historical independent scope #2491, not a new intake.
        event = row.get("event")
        family = row.get("event_family_id") or (event.get("event_family_id") if isinstance(event, dict) else None)
        if not isinstance(family, str) or not family or family in families:
            raise ValueError("unbound or duplicate NEWSFT forward card")
        families.add(family)
    registry = repo_root / NEWSFT_FORWARD_ROOT
    if registry.is_symlink() or registry.resolve() != registry or not registry.is_dir():
        raise ValueError("NEWSFT forward registry unavailable")
    local_paths = {path.relative_to(repo_root).as_posix() for path in registry.rglob("*")
                   if path.is_file() or path.is_symlink()}
    if not remote_paths or local_paths != remote_paths:
        raise ValueError("NEWSFT forward census incomplete")
    return head, main_raw, families, main_terminal


def reconcile_newsft_abstentions(repo_root: Path, root: Path) -> dict:
    """Original-owner opt-in reconciliation; no outcome fetch or admission."""
    repo_root, root = repo_root.resolve(), root.resolve()
    if root != (repo_root / NEWSFT_INTAKE_PATH).parent:
        raise ValueError("NEWSFT canonical owner root required")
    if (root / "OWNER_WRITE_INTENT.json").exists():
        raise ValueError("NEWSFT owner transaction pending")
    head, main_raw, families, main_terminal = _newsft_native_census(repo_root)
    intake = root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl"
    terminal = root / "NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"
    local_raw, prior = _publication_read(intake), _publication_read(terminal)
    if not (prior or b"").startswith(main_terminal):
        raise ValueError("NEWSFT terminal history missing or changed relative to main")
    terminal_families = validate_newsft_terminal_receipts(root)
    if terminal_families & families:
        raise ValueError("NEWSFT terminal/frozen conflict")
    rows = plan_newsft_abstentions(local_raw, main_raw, terminal_families, families,
                                  datetime.now(timezone.utc), head)
    if rows:
        after = (prior or b"") + _publication_append(rows)
        validate_newsft_terminal_receipts(root, terminal_bytes=after)
        # Recheck native main and local forward cards immediately before local
        # publication. This is not a remote compare-and-swap or timed proof;
        # final publication still requires the existing single-writer gate.
        if _newsft_native_census(repo_root) != (head, main_raw, families, main_terminal):
            raise ValueError("NEWSFT census changed during reconciliation")
        if (_publication_read(intake) != local_raw or _publication_read(terminal) != prior
                or (root / "OWNER_WRITE_INTENT.json").exists()):
            raise ValueError("NEWSFT reconciliation input changed")
        _publication_replace(terminal, after)
        validate_newsft_terminal_receipts(root)
    return {"contract": "NEWSFT_OWNER_RECONCILIATION_v1", "authority": AUTHORITY,
            "status": "LOCAL_ABSTENTION_READBACK" if rows else "NO_NEW_ABSTENTION",
            "census_main_sha": head, "terminal_rows_appended": len(rows),
            "new_frozen_cards": 0, "new_scored_outcomes": 0, "new_N50_admissions": 0,
            "freeze_authority": "BLOCKED_PENDING_INDEPENDENT_TIMED_ATTESTATION",
            "github_main_publication_verified": False}


def validate_newsft_terminal_receipts(root: Path, *, terminal_bytes: bytes | None = None) -> set[str]:
    """Read immutable missed/abstained dispositions, never authorize scoring."""
    records = _publication_rows(terminal_bytes if terminal_bytes is not None else
                                _publication_read(root / "NEWSFT_INTAKE_TERMINAL_RECEIPTS.jsonl"))
    if not records:
        return set()
    raw = _publication_read(root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl")
    intake = _publication_rows(raw)
    lines = (raw or b"").splitlines(keepends=True)
    # Verify an original Git blob as an exact append-only prefix, even after
    # later candidates have been appended. Cache only the requested digests.
    needed = {r.get("original_intake_git_blob_sha") for r in records}
    if any(not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha) for sha in needed):
        raise ValueError("invalid terminal intake blob identity")
    prefixes = {}
    offset = 0
    for index, line in enumerate(lines, 1):
        offset += len(line)
        if needed <= prefixes.keys():
            break
        prefix = raw[:offset]
        digest = hashlib.sha1(b"blob " + str(offset).encode("ascii") + b"\x00" + prefix).hexdigest()
        if digest in needed:
            prefixes[digest] = index
    families = set()
    identities = ("event_id", "event_family_id", "source_run_id", "primary_source_sha256",
                  "first_local_evidence_usable_utc")
    forbidden = ("outcome_retrieval_performed", "outcome_scoring_authorized", "admitted_to_N50",
                 "official_compass_effect", "market_or_portfolio_effect")
    baseline_keys = ("B0_HEADLINE_POLARITY", "B1_VERIFIED_FACT_IMMEDIATE_REACTION", "B2_NEWS_EVIDENCE_CARD")
    for record in records:
        line = record.get("original_intake_line")
        bound = prefixes.get(record["original_intake_git_blob_sha"], 0)
        if (record.get("contract") != "NEWSFT_INTAKE_TERMINAL_RECEIPT_v1"
                or record.get("authority") != AUTHORITY
                or record.get("status") not in {"MISSED_NO_TIMELY_FREEZE", "ABSTAINED"}
                or record.get("original_intake_path") !=
                "03_DAILY_CAPTURE_LOGS/catalyst_overlay/situation_room/NEWSFT_PROSPECTIVE_INTAKE.jsonl"
                or type(line) is not int or not 1 <= line <= bound
                or any(record.get(key) is not False for key in forbidden)):
            raise ValueError("invalid NEWSFT terminal receipt")
        source = intake[line - 1]
        if "adjudication_kind" in record:
            if not _newsft_automatic_receipt_valid(record, source):
                raise ValueError("invalid NEWSFT automated abstention receipt")
        elif (not isinstance(record.get("adjudication_reference"), str)
              or not re.fullmatch(r"https://github\.com/Donh91/Investering-Framework-Archive-v1/issues/1563#issuecomment-[0-9]+",
                                  record["adjudication_reference"])):
            raise ValueError("invalid NEWSFT owner adjudication reference")
        family = record.get("event_family_id")
        if (not isinstance(family, str) or not family or family in families
                or any(not record.get(key) or record[key] != source.get(key) for key in identities)
                or source.get("contract") != "NEWS_INTELLIGENCE_PROSPECTIVE_INTAKE_v1"
                or source.get("admitted_to_N50") is not False
                or source.get("outcome_scoring_authorized") is not False
                or any(key not in source or source[key] is not None for key in baseline_keys)):
            raise ValueError("conflicting NEWSFT terminal receipt")
        try:
            recorded = datetime.fromisoformat(record["recorded_utc"].replace("Z", "+00:00"))
            usable = datetime.fromisoformat(record["first_local_evidence_usable_utc"].replace("Z", "+00:00"))
            if recorded.tzinfo is None or usable.tzinfo is None or recorded < usable:
                raise ValueError("terminal clock before evidence")
        except (KeyError, AttributeError, TypeError, ValueError) as exc:
            raise ValueError("invalid NEWSFT terminal clock") from exc
        families.add(family)
    return families


def _publication_plan_entry(root: Path, path: Path, content: bytes, append: bool = False) -> dict:
    before = _publication_read(path)
    after = (before or b"") + content if append else content
    return {
        "path": path.relative_to(root).as_posix(),
        "before_sha256": _publication_digest(before),
        "after_sha256": _publication_digest(after),
        "operation": "APPEND" if append else "REPLACE",
        "content_utf8": content.decode("utf-8"),
    }


def _publication_receipt_path(root: Path, run_id: str) -> Path:
    return root / "write_receipts" / (hashlib.sha256(run_id.encode("utf-8")).hexdigest() + ".json")


def _publication_date_path(root: Path, date_utc: str) -> Path:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_utc):
        raise ValueError("invalid owner observation date")
    datetime.strptime(date_utc, "%Y-%m-%d")
    return root / date_utc[:4] / date_utc[5:7] / (date_utc + ".json")


def _publication_complete(root: Path, intent_path: Path, intent: dict) -> None:
    """Resume only the original, hash-bound publication; never regenerate intake."""
    digest = intent.get("intent_sha256")
    body = {key: value for key, value in intent.items() if key != "intent_sha256"}
    if (intent.get("contract") != "SITUATION_ROOM_OWNER_WRITE_INTENT_v1"
            or digest != _publication_digest(_publication_json(body))):
        raise ValueError("invalid owner write intent")
    run_id = intent["run_id"]
    dated = _publication_date_path(root, intent["observation_date_utc"])
    allowed = {
        dated.relative_to(root).as_posix(),
        "LATEST.json", "EVENT_LEDGER.jsonl", "NEWSFT_PROSPECTIVE_INTAKE.jsonl",
    }
    entries = intent["entries"]
    paths = [entry["path"] for entry in entries]
    if (not paths or len(paths) != len(set(paths))
            or set(paths) - allowed
            or not {dated.relative_to(root).as_posix(), "LATEST.json", "EVENT_LEDGER.jsonl"} <= set(paths)
            or paths[-1] != "LATEST.json"):
        raise ValueError("invalid owner write intent paths")
    planned = []
    # Preflight every target before mutating any of them. A different writer or
    # corrupt/partial external file is a conflict, not permission to overwrite.
    for entry in entries:
        target = root / entry["path"]
        current = _publication_read(target)
        current_digest = _publication_digest(current)
        if current_digest == entry["after_sha256"]:
            planned.append((target, None, entry["after_sha256"]))
            continue
        if current_digest != entry["before_sha256"]:
            raise ValueError("owner publication conflict: " + entry["path"])
        content = entry["content_utf8"].encode("utf-8")
        if entry["operation"] == "APPEND":
            content = (current or b"") + content
        elif entry["operation"] != "REPLACE":
            raise ValueError("invalid owner write intent operation")
        if _publication_digest(content) != entry["after_sha256"]:
            raise ValueError("owner write intent content mismatch")
        planned.append((target, content, entry["after_sha256"]))
    # Reject conflicting terminal receipts before changing any target.
    receipt = {
        "contract": "SITUATION_ROOM_OWNER_WRITE_RECEIPT_v1",
        "authority": AUTHORITY,
        "run_id": run_id,
        "observation_date_utc": intent["observation_date_utc"],
        "original_detection_time_utc": intent["original_detection_time_utc"],
        "result_sha256": intent["result_sha256"],
        "intent_sha256": digest,
        "published_sha256": {entry["path"]: entry["after_sha256"] for entry in entries},
        "status": "COMMITTED_LOCAL_READBACK",
        "github_main_publication_verified": False,
    }
    receipt_path = _publication_receipt_path(root, run_id)
    receipt["receipt_sha256"] = _publication_digest(_publication_json(receipt))
    receipt_bytes = _publication_json(receipt)
    existing_receipt = _publication_read(receipt_path)
    if existing_receipt is not None and existing_receipt != receipt_bytes:
        raise ValueError("conflicting owner publication receipt")
    for target, content, expected in planned:
        if content is not None:
            _publication_replace(target, content)
        if _publication_digest(_publication_read(target)) != expected:
            raise OSError("owner publication readback mismatch: " + target.name)
    if existing_receipt is None:
        _publication_replace(receipt_path, receipt_bytes)
    if _publication_read(receipt_path) != receipt_bytes:
        raise OSError("owner publication receipt readback mismatch")
    intent_path.unlink()


def _publication_prefix_matches(content: bytes | None, expected: str) -> bool:
    """A completed append-only ledger may grow, but its original bytes must survive."""
    if content is None:
        return False
    _publication_rows(content)
    digest = hashlib.sha256()
    if digest.hexdigest() == expected:
        return True
    for line in content.splitlines(keepends=True):
        digest.update(line)
        if digest.hexdigest() == expected:
            return True
    return False


def _verify_completed_publication(root, dated, previous, receipt, run_id, result_digest):
    published = receipt.get("published_sha256")
    date_key = dated.relative_to(root).as_posix()
    required = {date_key, "LATEST.json", "EVENT_LEDGER.jsonl"}
    if (not isinstance(published, dict) or not required <= set(published)
            or set(published) - (required | {"NEWSFT_PROSPECTIVE_INTAKE.jsonl"})
            or any(not isinstance(v, str) or not re.fullmatch(r"[a-f0-9]{64}", v) for v in published.values())
            or published[date_key] != result_digest):
        raise ValueError("completed owner publication binding invalid")
    if previous.get("run_id") == run_id and _publication_digest(_publication_read(dated)) != result_digest:
        raise ValueError("completed owner dated record mismatch")
    latest_raw = _publication_read(root / "LATEST.json")
    latest = json.loads(latest_raw) if latest_raw is not None else None
    if not isinstance(latest, dict) or not isinstance(latest.get("run_id"), str):
        raise ValueError("completed owner latest pointer missing or invalid")
    if latest["run_id"] == run_id and _publication_digest(latest_raw) != published["LATEST.json"]:
        raise ValueError("completed owner latest pointer mismatch")
    for key in ("EVENT_LEDGER.jsonl", "NEWSFT_PROSPECTIVE_INTAKE.jsonl"):
        if key in published and not _publication_prefix_matches(_publication_read(root / key), published[key]):
            raise ValueError("completed owner append-only history mismatch: " + key)


def write_outputs(root: Path, result: dict) -> dict:
    terminal_families = validate_newsft_terminal_receipts(root)
    date_utc = result["observation_date_utc"]
    dated = _publication_date_path(root, date_utc)
    run_id = result["run_id"]
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("owner result missing run identity")
    result_bytes = _publication_json(result)
    result_digest = _publication_digest(result_bytes)
    intent_path = root / "OWNER_WRITE_INTENT.json"

    # A pending transaction is the sole authority to repair a partial write.
    # A later invocation may finish that exact intent but cannot refresh its
    # evidence clock or create an intake from a legacy retained ledger row.
    if intent_path.exists():
        pending = json.loads(intent_path.read_bytes())
        if pending.get("run_id") == run_id and pending.get("result_sha256") != result_digest:
            raise ValueError("same owner run identity with different evidence")
        _publication_complete(root, intent_path, pending)
        if pending.get("run_id") == run_id:
            return {
                "status": "WROTE_INCOMING_RECORD",
                "authoritative_run_id": run_id,
                "authoritative_static_owner": is_static_dated_owner(result),
            }

    completed = _publication_receipt_path(root, run_id)
    if completed.exists():
        receipt = json.loads(completed.read_bytes())
        receipt_body = {key: value for key, value in receipt.items() if key != "receipt_sha256"}
        if (receipt.get("contract") != "SITUATION_ROOM_OWNER_WRITE_RECEIPT_v1"
                or receipt.get("authority") != AUTHORITY
                or receipt.get("run_id") != run_id or receipt.get("result_sha256") != result_digest
                or receipt.get("observation_date_utc") != date_utc
                or receipt.get("original_detection_time_utc") != result["detection_time_utc"]
                or receipt.get("status") != "COMMITTED_LOCAL_READBACK"
                or receipt.get("github_main_publication_verified") is not False
                or receipt.get("receipt_sha256") != _publication_digest(_publication_json(receipt_body))):
            raise ValueError("conflicting completed owner run identity")
        if not dated.exists():
            raise ValueError("completed owner run missing dated record")
        previous = json.loads(dated.read_bytes())
        if not isinstance(previous, dict):
            raise ValueError("completed owner dated record invalid")
        _verify_completed_publication(root, dated, previous, receipt, run_id, result_digest)
        return {
            "status": "RETAINED_PRIOR_RECORD",
            "authoritative_run_id": previous.get("run_id"),
            "rejected_run_id": run_id,
            "authoritative_static_owner": is_static_dated_owner(previous),
        }

    if dated.exists():
        previous = json.loads(dated.read_text())
        if retain_dated_record(previous, result):
            if previous != result:
                record_superseded(root, previous, result)
            return {
                "status": "RETAINED_PRIOR_RECORD",
                "authoritative_run_id": previous.get("run_id"),
                "rejected_run_id": run_id,
                "authoritative_static_owner": is_static_dated_owner(previous),
            }
        if previous != result:
            record_displaced(root, previous, result)

    latest = {
        "contract": "SITUATION_ROOM_DAILY_OWNER_LATEST_POINTER_v1",
        "authority": AUTHORITY,
        "observation_date_utc": date_utc,
        "daily_result": result["daily_result"],
        "run_status": result["run_status"],
        "run_id": run_id,
        "path": dated.as_posix(),
        "shared_row_tournament_eligible": False,
    }
    ledger = root / "EVENT_LEDGER.jsonl"
    intake = root / "NEWSFT_PROSPECTIVE_INTAKE.jsonl"
    history = _publication_rows(_publication_read(ledger))
    old_intake = _publication_rows(_publication_read(intake))
    existing = {str(row["event_id"]) for row in history if row.get("event_id")}
    family_seen = {row["event_family_id"] for row in history if row.get("event_family_id")}
    intake_families = {row["event_family_id"] for row in old_intake if row.get("event_family_id")} | terminal_families
    ledger_rows, intake_rows = [], []
    for event in result["events"]:
        if event["event_id"] in existing:
            continue
        candidate = prospective_intake_for_verified_event(event, result)
        if (candidate and event["event_family_id"] not in family_seen
                and event["event_family_id"] not in intake_families):
            intake_rows.append(candidate)
            intake_families.add(event["event_family_id"])
        row = dict(event)
        row["ledger_recorded_at_utc"] = result["detection_time_utc"]
        row["shared_row_tournament_eligible"] = False
        ledger_rows.append(row)
        existing.add(event["event_id"])
        if event.get("event_family_id"):
            family_seen.add(event["event_family_id"])

    # Freeze the append decisions BEFORE touching any target. The plan stores
    # only new JSONL rows, not a quadratic copy of historical ledgers.
    entries = [
        _publication_plan_entry(root, dated, result_bytes),
        _publication_plan_entry(root, ledger, _publication_append(ledger_rows), append=True),
    ]
    if intake_rows:
        entries.append(_publication_plan_entry(root, intake, _publication_append(intake_rows), append=True))
    entries.append(_publication_plan_entry(root, root / "LATEST.json", _publication_json(latest)))
    intent = {
        "contract": "SITUATION_ROOM_OWNER_WRITE_INTENT_v1",
        "authority": AUTHORITY,
        "run_id": run_id,
        "observation_date_utc": date_utc,
        "original_detection_time_utc": result["detection_time_utc"],
        "result_sha256": result_digest,
        "entries": entries,
    }
    intent["intent_sha256"] = _publication_digest(_publication_json(intent))
    _publication_replace(intent_path, _publication_json(intent))
    _publication_complete(root, intent_path, intent)
    return {
        "status": "WROTE_INCOMING_RECORD",
        "authoritative_run_id": run_id,
        "authoritative_static_owner": is_static_dated_owner(result),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-root", type=Path, default=Path("03_DAILY_CAPTURE_LOGS/catalyst_overlay/situation_room"))
    parser.add_argument("--date-utc", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--reconcile-newsft", action="store_true",
                        help="Opt-in original-owner negative-only reconciliation; no discovery or outcome retrieval")
    args = parser.parse_args()
    if args.reconcile_newsft:
        print(json.dumps(reconcile_newsft_abstentions(Path.cwd(), args.output_root), sort_keys=True))
        return
    result = run(args.output_root, args.date_utc, timeout=args.timeout)
    write_outputs(args.output_root, result)
    print(json.dumps({"run_id": result["run_id"], "daily_result": result["daily_result"], "run_status": result["run_status"]}, sort_keys=True))
    if result["daily_result"] == "COLLECTOR_FAILURE":
        raise SystemExit(2)
    if result["daily_result"] in {
        "UNKNOWN_DUE_TO_SOURCE_FAILURE",
        "REVIEW_REQUIRED_UNRESOLVED_CANDIDATES",
        "REVIEW_REQUIRED_UNVERIFIED_DISCOVERY",
    }:
        raise SystemExit(78)


if __name__ == "__main__":
    main()
