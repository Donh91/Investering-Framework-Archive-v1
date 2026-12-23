"""Detached synthetic T14 terminal-vintage gate; no filesystem/network/source reads."""
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import re

LEADS = (24, 48, 72, 96, 120, 144, 168)
ASSETS = ("BTC", "ETH")
HEX = re.compile(r"[0-9a-f]{64}")
CLOCK = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
PRICE = re.compile(r"(?:0|[1-9]\d*)(?:\.\d+)?")
def utc(s):
    if type(s) is not str or not CLOCK.fullmatch(s):
        raise ValueError("clock")
    t=datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    if t.strftime("%Y-%m-%dT%H:%M:%SZ") != s:
        raise ValueError("clock")
    return t
def sha(s):
    return type(s) is str and HEX.fullmatch(s) is not None
def dec(s):
    if type(s) is not str or len(s)>128 or not PRICE.fullmatch(s):
        raise ValueError("close_decimal")
    v=Decimal(s)
    if not v.is_finite() or v<=0:
        raise ValueError("close_decimal")
    return v
@dataclass(frozen=True)
class Slot:
    asset: str
    target: str
    lead: int
    venue: str="BINANCE_SPOT"
    quote: str="USDT"
    @property
    def endpoint(self):
        return (self.asset,self.venue,self.quote,self.target)
@dataclass(frozen=True)
class QualifiedPair:
    # Construct ONLY from independently authenticated caller adapter after native helper PAIRABLE.
    # This dataclass is not proof of authenticity. All hashes are caller-verified, not self-attested.
    slot: Slot
    native_pair_key: tuple # (prereg binding, memory row sha, asset, target)
    score_row_sha: str
    terminal_source_sha: str  # enclosing capture bytes; may differ across transport
    terminal_asset: str
    terminal_venue: str
    terminal_quote: str
    terminal_open: str
    terminal_end: str
    terminal_close: str # exact source decimal token; no float roundtrip
    native_score_close: str # independently extracted original score decimal
@dataclass(frozen=True)
class Unavailable:
    slot: Slot
    reason: str # caller resolved absent/invalid individual qualification, never silently dropped
@dataclass(frozen=True)
class Gate:
    status: str
    intended: int
    paired: int
    unavailable: int
    endpoint_prices: tuple=()
    reasons: tuple=()
def slot_ok(s):
    return (type(s) is Slot and s.asset in ASSETS and s.venue=="BINANCE_SPOT"
            and s.quote=="USDT" and type(s.lead) is int and s.lead in LEADS
            and utc(s.target).hour==utc(s.target).minute==utc(s.target).second==0)

def terminal_gate(expected, observations, *, binding_sha):
    """Pure guard; expected is independently frozen grid, upstream qualification mandatory.
    No access to market/outcome reader. The exact qualified endpoint mapping is its only output
    on success. Explicit unavailable slots stay in denominator for separate coverage gate.
    A conflict/duplicate/malformed/incomplete census stops the cohort, not a row.
    """
    n=len(expected) if type(expected) in (tuple,list) else 0
    def stop(reason):
        return Gate("UNKNOWN_SOURCE_CONTRADICTION",n,0,n,reasons=(reason,))
    try:
        if not sha(binding_sha) or n==0 or type(observations) not in (tuple,list):
            return stop("MANIFEST")
        if not all(slot_ok(s) for s in expected) or len(set(expected))!=n:
            return stop("MANIFEST")
        expected_set=set(expected)
        by_slot={}
        native_keys=set()
        seen_score_assets=set()
        # First complete structural census, before examining any terminal values.
        if any(type(x) not in (QualifiedPair,Unavailable) or not slot_ok(x.slot)
               or x.slot not in expected_set for x in observations):
            return stop("UNEXPECTED_OR_INVALID_SLOT")
        if len({x.slot for x in observations})!=len(observations):
            return stop("DUPLICATE_SLOT")
        by_slot={x.slot:x for x in observations}
        if set(by_slot)!=expected_set:
            return stop("INCOMPLETE_CENSUS")
        endpoints={}
        reasons={}
        p=0
        # Order independent errors and mapping via canonical slot order.
        for slot in sorted(expected_set,key=lambda s:(s.target,s.asset,s.lead)):
            x=by_slot[slot]
            if type(x) is Unavailable:
                if type(x.reason) is not str or x.reason not in (
                    "MISSING_ORIGINAL","MISSING_SOURCE","LATE_CLOCK","ENDPOINT_UNAVAILABLE",
                    "NATIVE_PAIR_UNQUALIFIED"):
                    return stop("INVALID_UNAVAILABLE_REASON")
                reasons[x.reason]=reasons.get(x.reason,0)+1
                continue
            k=x.native_pair_key
            if (type(k) is not tuple or len(k)!=4 or k[0]!=binding_sha
                    or not sha(k[1]) or k[2:]!=(slot.asset,slot.target)
                    or not sha(x.score_row_sha) or not sha(x.terminal_source_sha)):
                return stop("PAIR_BINDING")
            if k in native_keys or (x.score_row_sha,slot.asset) in seen_score_assets:
                return stop("DUPLICATE_NATIVE_PAIR")
            native_keys.add(k)
            seen_score_assets.add((x.score_row_sha,slot.asset))
            if ((x.terminal_asset,x.terminal_venue,x.terminal_quote,x.terminal_end)!=slot.endpoint
                    or utc(x.terminal_open)+timedelta(hours=1)!=utc(slot.target)):
                return stop("TERMINAL_IDENTITY")
            close=dec(x.terminal_close)
            if close!=dec(x.native_score_close):
                return stop("NATIVE_SCORE_CLOSE_MISMATCH")
            if slot.endpoint in endpoints and endpoints[slot.endpoint]!=close:
                return stop("CROSS_ROW_TERMINAL_CLOSE_MISMATCH")
            endpoints[slot.endpoint]=close
            p+=1
        # canonical EXACT decimal without normalize() context rounding
        def canon(v):
            s=format(v,"f")
            return s.rstrip("0").rstrip(".") if "." in s else s
        return Gate("SOURCE_CENSUS_CONSISTENT",n,p,n-p,
                    tuple((k,canon(v)) for k,v in sorted(endpoints.items())),
                    tuple(sorted(reasons.items())))
    except (ValueError,TypeError,AttributeError,OverflowError):
        return stop("MALFORMED")
