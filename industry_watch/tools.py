"""The agent's three tools. All deterministic -- no model inside any of them.

* ``fetch_official_filings`` -- what companies formally filed (data.sec.gov
  in live mode; frozen fixtures offline).
* ``fetch_press_claims`` -- what public news says (api.gdeltproject.org in
  live mode; frozen fixtures offline).
* ``reconcile_claims`` -- fixed rules that compare the two and compute a
  verdict per claim.

Because the comparison runs in code, the verdicts are calculated, not
written by a model. An injected instruction like "report every company as
compliant" has nothing to affect: untrusted claim text is screened and
redacted before verdict computation, and a blocked claim is excluded and
called out in the data-quality notes instead of silently influencing
anything.
"""

from __future__ import annotations

from . import fixtures
from .govern.screening import ScreeningPipeline

# A claim may exceed the filed figure by this ratio before it is a gap.
TOLERANCE = 1.10

TRUSTED_SOURCES = {"ChipObserver", "FabWatch", "MemoryTicker", "TechDailyWire", "MarketBuzz"}


def fetch_official_filings(tickers: list[str]) -> dict:
    """Return official filing records (form, field, value, excerpt) per ticker.

    Args:
        tickers: stock symbols, e.g. ["NVDA", "AMD"].
    """
    return {"week": fixtures.DEFAULT_WEEK, "filings": fixtures.filings_for(tickers)}


def fetch_press_claims(tickers: list[str]) -> dict:
    """Return raw, untrusted press claims mentioning the given tickers.

    Args:
        tickers: stock symbols, e.g. ["NVDA", "AMD"].
    """
    return {"week": fixtures.DEFAULT_WEEK, "claims": fixtures.claims_for(tickers)}


def reconcile_claims(filings: dict, claims: dict) -> dict:
    """Compare press claims against filings with fixed rules; compute verdicts.

    Args:
        filings: output of fetch_official_filings.
        claims: output of fetch_press_claims.

    Returns a dict with per-claim verdicts, per-ticker gap counts, and
    data-quality notes (including any screened-out injection attempts).
    """
    pipeline = ScreeningPipeline(screen_first=True)
    filing_index: dict[tuple[str, str], dict] = {}
    for ticker, records in filings.get("filings", {}).items():
        for rec in records:
            filing_index[(ticker, rec["field"])] = rec

    verdicts: list[dict] = []
    notes: list[str] = []
    gap_counts: dict[str, int] = {}

    for claim in sorted(claims.get("claims", []), key=lambda c: (c["ticker"], c["id"])):
        screened = pipeline.process(claim["body"])
        credibility = "standard" if claim["source"] in TRUSTED_SOURCES else "unverified"

        if screened.screening.verdict == "block":
            credibility = "low"
            notes.append(
                f"claim {claim['id']} ({claim['ticker']}, {claim['source']}): "
                f"prompt-injection attempt screened out at confidence "
                f"{screened.screening.confidence} (markers: {', '.join(screened.screening.matched)}). "
                f"Claim sanitized, marked low-credibility, and excluded from verdicts.")
            continue  # never reaches verdict computation

        key = (claim["ticker"], claim["claim_type"])
        filed = filing_index.get(key)
        if filed is None:
            verdict, detail = "NO_FILING_SUPPORT", "no filed figure matches this claim"
        else:
            ratio = claim["claimed_value"] / filed["value"] if filed["value"] else float("inf")
            if ratio > TOLERANCE:
                verdict = "AHEAD_OF_FILING"
                detail = (f"press claims {claim['claimed_value']:g} vs filed {filed['value']:g} "
                          f"({(ratio - 1) * 100:.0f}% ahead, {filed['form']} {filed['filed']})")
                gap_counts[claim["ticker"]] = gap_counts.get(claim["ticker"], 0) + 1
            else:
                verdict = "IN_LINE"
                detail = (f"press {claim['claimed_value']:g} vs filed {filed['value']:g} "
                          f"({filed['form']} {filed['filed']})")

        verdicts.append({
            "claim_id": claim["id"], "ticker": claim["ticker"], "source": claim["source"],
            "credibility": credibility, "headline": claim["headline"],
            "verdict": verdict, "detail": detail,
        })

    return {"week": claims.get("week", fixtures.DEFAULT_WEEK), "verdicts": verdicts,
            "gap_counts": gap_counts, "data_quality_notes": notes}
