
import math,statistics,hashlib,json,re
H=3600000
MODEL_ID="RANGE_PHASE_V1"
ASSETS=("BTCUSDT","ETHUSDT")
VENUE="BINANCE_SPOT"
def fail(code): raise ValueError(code)
def positive(v):
    return type(v) in (int,float) and math.isfinite(v) and v>0
def time_int(v):return type(v) is int and v>=0
def sign(v):return 1 if v>0 else -1 if v<0 else 0
def seal(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def valid_sha(v):return type(v) is str and bool(re.fullmatch(r"[a-f0-9]{64}",v)) and v!="0"*64

def _range_phase_math(btc_closes,eth_closes,btc_ohlc,horizon_h):
    """Exact exposed DEV formula only. No issuance/source authority."""
    if type(horizon_h) is not int or horizon_h not in (336,720):fail("HORIZON_NOT_SUPPORTED")
    if len(btc_closes)!=673 or len(eth_closes)!=673 or len(btc_ohlc)!=672:fail("WINDOW_INCOMPLETE")
    p0=btc_closes[-1]
    r=[math.log(v/u) for u,v in zip(btc_closes,btc_closes[1:])]
    sigma=statistics.stdev(r)
    if not math.isfinite(sigma) or sigma<=0:fail("ZERO_OR_INVALID_VOLATILITY")
    r_b=math.log(p0/btc_closes[0]);r_e=math.log(eth_closes[-1]/eth_closes[0])
    low=min(row[2] for row in btc_ohlc);high=max(row[1] for row in btc_ohlc)
    if not high>low>0 or not low<=p0<=high:fail("INVALID_RANGE")
    x=2*(math.log(p0)-math.log(low))/(math.log(high)-math.log(low))-1
    phase="TREND" if sign(r_b)==sign(r_e)!=0 and abs(r_b)/(sigma*math.sqrt(672))>=1 else "RANGE"
    factor=sign(r_b)*max(0,sign(r_b)*x) if phase=="TREND" else -x
    mu=.5*sigma*math.sqrt(horizon_h)*factor
    if not math.isfinite(mu):fail("NONFINITE_OUTPUT")
    return mu,phase

def experimental_btc_reference(*,rows,origin_ms,cutoff_ms,issue_ms,horizon_h,asset,external_admission):
    """
    Detached mathematical candidate only. Caller must independently verify real
    #2567 source gate and original artifact provenance; fields/hashes here
    establish structural binding, not authenticity. Cannot emit official forecast.
    rows: two asset lists. Each first row is a previous close anchor, 672 subsequent
    rows contain OHLC; row end_ms is the exact settled boundary (=open+1h).
    known_at_ms must be real first-known or conservative durable actual receipt,
    not market timestamp or reconstructed historical publication.
    """
    if asset!="BTCUSDT":fail("NO_QUALIFIED_NONFLAT_ETH_MODEL")
    if type(horizon_h) is not int or horizon_h not in (336,720):fail("HORIZON_NOT_SUPPORTED")
    if not all(time_int(x) for x in (origin_ms,cutoff_ms,issue_ms)) or origin_ms%H or origin_ms>cutoff_ms or cutoff_ms>issue_ms:fail("CLOCK_ORDER")
    if issue_ms>=origin_ms+24*H:fail("LATE_ISSUANCE_AFTER_FIRST_TARGET")
    if not isinstance(external_admission,dict) or external_admission.get("disposition")!="VERIFIED_FOR_EXPERIMENT" or not valid_sha(external_admission.get("receipt_sha256")):fail("EXTERNAL_ADMISSION_REQUIRED")
    if external_admission.get("origin_ms")!=origin_ms or external_admission.get("cutoff_ms")!=cutoff_ms:fail("ADMISSION_CLOCK_BINDING")
    if not isinstance(rows,dict) or set(rows)!=set(ASSETS):fail("ASSET_SET_MISMATCH")
    validated={};ohlcs={}
    for sym in ASSETS:
        seq=rows[sym]
        if not isinstance(seq,list) or len(seq)!=673:fail("WINDOW_INCOMPLETE")
        closes=[];ohlc=[]
        for i,row in enumerate(seq):
            if not isinstance(row,dict) or row.get("symbol")!=sym or row.get("venue")!=VENUE:fail("SOURCE_IDENTITY_MISMATCH")
            expected=origin_ms-(672-i)*H
            if type(row.get("end_ms")) is not int or row["end_ms"]!=expected:fail("NONCONTIGUOUS_OR_FUTURE_BAR")
            kt=row.get("known_at_ms")
            if not time_int(kt) or not expected<=kt<=cutoff_ms:fail("SOURCE_KNOWLEDGE_TIME")
            if not valid_sha(row.get("source_payload_sha256")):fail("SOURCE_CUSTODY_MISSING")
            close=row.get("close")
            if not positive(close):fail("INVALID_CLOSE")
            closes.append(close)
            if i:
                op,high,low=(row.get(k) for k in ("open","high","low"))
                if not all(positive(v) for v in (op,high,low)) or not low<=min(op,close)<=max(op,close)<=high:fail("INVALID_OHLC")
                if type(row.get("open_ms")) is not int or row["open_ms"]!=expected-H:fail("WRONG_BAR_OPEN")
                ohlc.append((op,high,low,close))
        validated[sym]=closes;ohlcs[sym]=ohlc
    inp=seal(rows)
    if external_admission.get("input_manifest_sha256")!=inp:fail("ADMISSION_INPUT_BINDING")
    mu,phase=_range_phase_math(validated["BTCUSDT"],validated["ETHUSDT"],ohlcs["BTCUSDT"],horizon_h)
    p0=validated["BTCUSDT"][-1]
    n=horizon_h//24
    points=[]
    for k in range(n+1):
        try: price=p0*math.exp(mu*(k/n))
        except OverflowError:fail("NONFINITE_OUTPUT")
        if not positive(price):fail("NONFINITE_OUTPUT")
        points.append({"target_ms":origin_ms+k*24*H,"price":price})
    result={"contract":"RANGE_PHASE_V1_DETACHED_EXPERIMENT","model_id":MODEL_ID,"asset":asset,"venue":VENUE,"origin_ms":origin_ms,"cutoff_ms":cutoff_ms,"issue_ms":issue_ms,"horizon_h":horizon_h,"target_ms":origin_ms+horizon_h*H,"input_manifest_sha256":inp,"external_admission_receipt_sha256":external_admission["receipt_sha256"],"phase":phase,"terminal_log_move":mu,"points":points,"direction":"UP" if mu>0 else "DOWN" if mu<0 else "NO_EDGE","confidence":"UNCALIBRATED","interval":None,"authority":"RESEARCH_ONLY_NO_OFFICIAL_PUBLIC_OR_ACTION_AUTHORITY","source_authentication":"EXTERNAL_GATE_REQUIRED_NOT_PERFORMED_BY_THIS_FUNCTION"}
    return {**result,"output_sha256":seal(result)}
