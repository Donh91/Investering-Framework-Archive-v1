"""Synthetic terminal-vintage controls; no native archive imports or source reads."""
import unittest
from research.pullback_forensics.terminal_vintage_guard import (
    QualifiedPair, Slot, Unavailable, terminal_gate,
)

def synthetic_caller(expected, observations, binding_sha, coverage_gate, loss_reader):
    """Boundary simulation; coverage decision is separate original prereg gate.
    Never calls downstream on source contradiction or insufficient coverage.
    The reader receives only canonical frozen terminal mapping, not a new selected vintage.
    """
    result=terminal_gate(expected,observations,binding_sha=binding_sha)
    if result.status!="SOURCE_CENSUS_CONSISTENT":
        return result,None
    if result.paired==0:
        return result,None
    try:
        covered=coverage_gate(result)
    except Exception:
        return result,None
    if covered is not True:
        return result,None
    return result,loss_reader(result.endpoint_prices)

# Synthetic fixtures only. No imports of native archive modules or actual files.
from dataclasses import replace
B="b"*64
T="2027-01-05T00:00:00Z"
O="2027-01-04T23:00:00Z"
S1=Slot("BTC",T,24)
S2=Slot("BTC",T,48)
def pair(slot=S1, m="a", s="c", source="d", close="100"):
    return QualifiedPair(slot,(B,m*64,slot.asset,slot.target),s*64,source*64,
                         slot.asset,slot.venue,slot.quote,O,slot.target,close,close)
class GuardTests(unittest.TestCase):
    def run_gate(self,rows,expected=(S1,S2),binding=B,coverage=True):
        calls=[]
        result,value=synthetic_caller(expected,rows,binding,lambda r:coverage,
                                       lambda data:calls.append(data) or "synthetic reader")
        return result,value,calls
    def rejected(self,rows,reason,**kw):
        g,v,c=self.run_gate(rows,**kw)
        self.assertEqual(g.status,"UNKNOWN_SOURCE_CONTRADICTION")
        self.assertEqual(g.reasons,(reason,))
        self.assertEqual((g.intended,g.paired,g.unavailable),(2,0,2))
        self.assertEqual(c,[])
        self.assertIsNone(v)
    def test_equal_vintages_distinct_enclosures(self):
        g,v,c=self.run_gate([pair(),pair(S2,"e","f","1","100.000")])
        self.assertEqual((g.status,g.intended,g.paired,g.unavailable),
                         ("SOURCE_CENSUS_CONSISTENT",2,2,0))
        self.assertEqual(c,[((S1.endpoint,"100"),)])
    def test_conflict_no_reader(self):
        a,b=pair(),pair(S2,"e","f","1","101")
        self.rejected([a,b],"CROSS_ROW_TERMINAL_CLOSE_MISMATCH")
        self.rejected([b,a],"CROSS_ROW_TERMINAL_CLOSE_MISMATCH")
    def test_duplicate_slot(self):
        self.rejected([pair(),pair(),pair(S2,"e","f")],"DUPLICATE_SLOT")
    def test_incomplete_census(self):
        self.rejected([pair()],"INCOMPLETE_CENSUS")
    def test_explicit_missing_keeps_denominator(self):
        g,v,c=self.run_gate([pair(),Unavailable(S2,"MISSING_SOURCE")],coverage=False)
        self.assertEqual((g.intended,g.paired,g.unavailable),(2,1,1))
        self.assertEqual(g.reasons,(("MISSING_SOURCE",1),))
        self.assertEqual(c,[])
    def test_invalid_reason(self):
        self.rejected([pair(),Unavailable(S2,"arbitrary")],"INVALID_UNAVAILABLE_REASON")
    def test_wrong_score_close(self):
        self.rejected([pair(),replace(pair(S2,"e","f"),native_score_close="101")],
                      "NATIVE_SCORE_CLOSE_MISMATCH")
    def test_wrong_terminal_identity(self):
        for kw in (dict(terminal_asset="ETH"),dict(terminal_venue="OTHER"),
                   dict(terminal_quote="USD"),dict(terminal_end=O),dict(terminal_open=T)):
            self.rejected([pair(),replace(pair(S2,"e","f"),**kw)],"TERMINAL_IDENTITY")
    def test_duplicate_original_memory_pair(self):
        self.rejected([pair(),pair(S2,"a","f")],"DUPLICATE_NATIVE_PAIR")
    def test_duplicate_score_for_asset(self):
        self.rejected([pair(),pair(S2,"e","c")],"DUPLICATE_NATIVE_PAIR")
    def test_invalid_price(self):
        for p in (True,100.0,"NaN","Inf","0","-1","1e2"," 100","100 "):
            self.rejected([pair(),pair(S2,"e","f",close=p)],"MALFORMED")
    def test_decimal_precision_not_rounded(self):
        self.rejected([pair(close="100.00000000000000000000000000001"),
                       pair(S2,"e","f",close="100.00000000000000000000000000002")],
                      "CROSS_ROW_TERMINAL_CLOSE_MISMATCH")
    def test_wrong_binding(self):
        self.rejected([pair(),pair(S2,"e","f")],"PAIR_BINDING",binding="1"*64)
    def test_invalid_hash(self):
        self.rejected([pair(),replace(pair(S2,"e","f"),terminal_source_sha="x"*64)],
                      "PAIR_BINDING")
    def test_unexpected_slot(self):
        self.rejected([pair(),pair(Slot("BTC",T,72),"e","f")],"UNEXPECTED_OR_INVALID_SLOT")
    def test_duplicate_manifest(self):
        self.rejected([pair()],"MANIFEST",expected=(S1,S1))
    def test_wrong_venue_manifest(self):
        self.rejected([pair()],"MANIFEST",expected=(S1,replace(S2,venue="OTHER")))
    def test_order_independent_success(self):
        a,b=pair(),pair(S2,"e","f","1","100.0")
        self.assertEqual(self.run_gate([a,b]),self.run_gate([b,a]))
    def test_distinct_assets_same_score_row_valid(self):
        eth=Slot("ETH",T,24)
        g,v,c=self.run_gate([pair(),pair(eth,close="50")],expected=(S1,eth))
        self.assertEqual(g.paired,2)
        self.assertEqual(len(g.endpoint_prices),2)
    def test_mixed_invalid_duplicate_order(self):
        rows=[pair(),pair(),pair(Slot("BTC",T,72),"e","f")]
        self.assertEqual(self.run_gate(rows),self.run_gate(list(reversed(rows))))
        self.rejected(rows,"UNEXPECTED_OR_INVALID_SLOT")
    def test_truthy_unknown_coverage(self):
        g,v,c=self.run_gate([pair(),pair(S2,"e","f")],coverage="UNKNOWN")
        self.assertEqual(c,[])
        self.assertIsNone(v)
    def test_truthy_dict_coverage(self):
        g,v,c=self.run_gate([pair(),pair(S2,"e","f")],coverage={"status":"UNKNOWN"})
        self.assertEqual(c,[])
        self.assertIsNone(v)
    def test_zero_pairs_coverage_true(self):
        g,v,c=self.run_gate([Unavailable(S1,"MISSING_SOURCE"),
                              Unavailable(S2,"MISSING_SOURCE")],coverage=True)
        self.assertEqual(c,[])
        self.assertIsNone(v)
    def test_coverage_callback_raise(self):
        calls=[]
        def fail(_):
            raise RuntimeError("synthetic coverage error")
        g,v=synthetic_caller((S1,S2),[pair(),pair(S2,"e","f")],B,fail,
                             lambda data:calls.append(data))
        self.assertEqual(calls,[])
        self.assertIsNone(v)
    def test_unknown_all_slots(self):
        g,v,c=self.run_gate([Unavailable(S1,"MISSING_ORIGINAL"),
                              Unavailable(S2,"MISSING_SOURCE")],coverage=False)
        self.assertEqual((g.intended,g.paired,g.unavailable),(2,0,2))
        self.assertEqual(c,[])
if __name__=="__main__":
    unittest.main(verbosity=2)
