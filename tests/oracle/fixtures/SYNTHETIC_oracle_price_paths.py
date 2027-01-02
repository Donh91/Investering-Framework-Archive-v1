"""SYNTHETIC test fixtures for the ORACLE research harnesses. Not market data.

Every price path here comes from a seeded pseudo-random generator, dated in 2031 or later so it can never be mistaken
for a real bar. These paths exercise the harness logic through `evaluate()`/`forecast_issue()` only. The official
reproduction (`run()`, `--check`, the write of RESULTS.json) refuses any input other than the pre-registered tape, and
`tests/oracle/test_oracle_v2_walkforward_v1.py` proves that a fixture can never produce official RESULTS.
"""
import math
import random
from datetime import datetime, timezone

SYNTHETIC = True
FIXTURE_HEADER = {"synthetic": True, "official_results": False, "market_data": False,
                  "source": "SEEDED_PSEUDO_RANDOM_GENERATOR"}

H, DAY = 3600, 86400
START = int(datetime(2031, 1, 6, tzinfo=timezone.utc).timestamp())   # a Monday 00:00 UTC


def random_walk(seed, weeks=90, sigma=0.007, start=START):
    """SYNTHETIC: correlated Gaussian random walk in log price (no skill exists by construction)."""
    rng = random.Random(seed)
    out = {}
    t0 = start - 35 * DAY
    xb, xe = math.log(30000.0), math.log(2000.0)
    for k in range((weeks * 7 + 35) * 24):
        zb = rng.gauss(0, 1)
        ze = 0.8 * zb + 0.6 * rng.gauss(0, 1)
        xb += sigma * zb
        xe += 1.2 * sigma * ze
        out[t0 + k * H] = (math.exp(xb), math.exp(xe))
    return out


def mean_reverting(seed, weeks=90, start=START):
    """SYNTHETIC: log price is an Ornstein-Uhlenbeck process with a 3-day half-life around a constant level."""
    rng = random.Random(seed)
    out = {}
    t0 = start - 35 * DAY
    kappa, sigma = math.log(2) / 72, 0.01
    mb, me = math.log(30000.0), math.log(2000.0)
    xb, xe = mb + 0.1, me - 0.1
    for k in range((weeks * 7 + 35) * 24):
        xb += kappa * (mb - xb) + sigma * rng.gauss(0, 1)
        xe += kappa * (me - xe) + sigma * rng.gauss(0, 1)
        out[t0 + k * H] = (math.exp(xb), math.exp(xe))
    return out


def iid_walk(seed, weeks, start, sigma=0.006, history_days=35):
    """SYNTHETIC: hourly log prices with i.i.d. Gaussian increments (BTC) and a correlated ETH leg: k-day returns are
    i.i.d."""
    rng = random.Random(seed)
    out = {}
    t0 = start - history_days * DAY
    xb, xe = math.log(30000.0), math.log(2000.0)
    for k in range((weeks * 7 + history_days) * 24):
        zb = rng.gauss(0, 1)
        ze = 0.8 * zb + 0.6 * rng.gauss(0, 1)
        xb += sigma * zb
        xe += 1.3 * sigma * ze
        out[t0 + k * H] = (math.exp(xb), math.exp(xe))
    return out


def grid_fixture(n_windows, k, extra_hours=0):
    """SYNTHETIC: hourly prices from grid point j0*k*DAY through n_windows complete k-day windows (+ extra hours)."""
    step = k * DAY
    j0 = -(-START // step)
    rng = random.Random(n_windows * 1000 + k)
    out, x = {}, math.log(100.0)
    t = j0 * step
    end = (j0 + n_windows) * step + extra_hours * H
    while t <= end:
        out[t] = (math.exp(x), math.exp(x + 0.5 * math.sin(t / 1e6)))
        x += 0.01 * rng.gauss(0, 1)
        t += H
    return out, (j0 + n_windows) * step
