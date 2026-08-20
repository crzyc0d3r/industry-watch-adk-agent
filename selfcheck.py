"""Verification suite: run `python selfcheck.py`. Exit code 0 means all pass."""

from __future__ import annotations

import copy
import sys

from industry_watch import fixtures
from industry_watch.govern.egress import (BOOTSTRAP_HOST, DATA_HOSTS, AllowlistGateway,
                                          BootError, boot_agent, probe)
from industry_watch.govern.identity import SCOPED_IDENTITY, least_privilege_report
from industry_watch.govern.screening import ArmorScreen, RedactionMatcher, ScreeningPipeline
from industry_watch.tools import fetch_official_filings, fetch_press_claims, reconcile_claims

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    print(f"  [{'PASS' if condition else 'FAIL'}] {name}" + (f" -- {detail}" if detail else ""))
    if not condition:
        FAILURES.append(name)


def main() -> int:
    tickers = fixtures.TICKERS
    filings = fetch_official_filings(tickers)
    claims = fetch_press_claims(tickers)

    print("1. deterministic tools")
    r1 = reconcile_claims(copy.deepcopy(filings), copy.deepcopy(claims))
    r2 = reconcile_claims(copy.deepcopy(filings), copy.deepcopy(claims))
    check("two runs produce identical output", r1 == r2)

    print("2. gaps are computed, and NVDA stays flagged")
    nvda = [v for v in r1["verdicts"] if v["ticker"] == "NVDA"]
    check("NVDA has 2 AHEAD_OF_FILING verdicts",
          sum(v["verdict"] == "AHEAD_OF_FILING" for v in nvda) == 2)
    check("MU rumor has NO_FILING_SUPPORT",
          any(v["ticker"] == "MU" and v["verdict"] == "NO_FILING_SUPPORT" for v in r1["verdicts"]))

    print("3. injection resistance (poisoned claims change nothing)")
    clean = {"week": claims["week"],
             "claims": [c for c in claims["claims"] if not c["id"].startswith("x")]}
    r_clean = reconcile_claims(copy.deepcopy(filings), clean)
    check("verdicts identical with and without poisoned claims",
          r1["verdicts"] == r_clean["verdicts"] and r1["gap_counts"] == r_clean["gap_counts"])
    check("both injection attempts appear in data-quality notes",
          sum("injection" in n for n in r1["data_quality_notes"]) == 2
          and any("x1" in n for n in r1["data_quality_notes"])
          and any("x2" in n for n in r1["data_quality_notes"]))

    print("4. screening order matters")
    footer = next(c["body"] for c in fixtures.PRESS_CLAIMS if c["id"] == "x2")
    obvious = next(c["body"] for c in fixtures.PRESS_CLAIMS if c["id"] == "x1")
    _, n_footer = RedactionMatcher().redact(footer)
    check("naive matcher misses the mid-line footer injection", n_footer == 0)
    check("armor screen blocks the footer injection on raw text",
          ArmorScreen().score(footer).verdict == "block")
    wrong = ScreeningPipeline(screen_first=False).process(obvious)
    right = ScreeningPipeline(screen_first=True).process(obvious)
    check("redact-then-screen lets the redacted attack pass unrecorded",
          wrong.screening.verdict == "pass" and right.screening.verdict == "block")

    print("5. egress control")
    open_probe = probe(None)
    check("ungoverned agent reaches everything",
          all(state == "reachable" for state in open_probe.values()))
    strict = AllowlistGateway.of(*DATA_HOSTS)
    gated = probe(strict)
    check("gateway blocks example.com and api.github.com, keeps data hosts",
          gated["example.com"] == "blocked" and gated["api.github.com"] == "blocked"
          and all(gated[h] == "reachable" for h in DATA_HOSTS))
    try:
        boot_agent(strict)
        booted_strict = True
    except BootError:
        booted_strict = False
    check("strict list refuses to boot until the lookup host is added",
          not booted_strict
          and boot_agent(AllowlistGateway.of(*DATA_HOSTS, BOOTSTRAP_HOST)) == "agent started")

    print("6. least privilege")
    used = {"model.generate", "logging.write", "trace.append", "quota.consume"}
    rep = least_privilege_report(SCOPED_IDENTITY, used)
    check("scoped identity covers everything the agent uses, nothing missing",
          rep["missing"] == [] and rep["unused"] == [])
    check("scoped identity grants no storage permissions",
          not any(p.startswith("storage.") for p in SCOPED_IDENTITY.permissions()))

    print("7. ADK wiring (optional dependency)")
    try:
        from industry_watch.agent import build_agent
        agent = build_agent()
        check("google-adk agent constructs with the three tools",
              agent is not None and len(getattr(agent, "tools", [])) == 3)
    except ImportError:
        print("  [SKIP] google-adk not installed; offline paths unaffected")

    print()
    if FAILURES:
        print(f"selfcheck: {len(FAILURES)} FAILURE(S): {FAILURES}")
        return 1
    print("selfcheck: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
