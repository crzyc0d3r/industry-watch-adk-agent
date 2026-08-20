"""Offline end-to-end run: report first, then the governance walkthrough.

    python -m industry_watch.demo [--tickers NVDA,AMD] [--skip-govern]
"""

from __future__ import annotations

import argparse

from . import fixtures, report
from .govern.egress import (BOOTSTRAP_HOST, DATA_HOSTS, LESSON, AllowlistGateway,
                            BootError, boot_agent, probe)
from .govern.identity import (DEFAULT_RUNTIME_IDENTITY, SCOPED_IDENTITY,
                              PermissionRecorder, least_privilege_report)
from .tools import fetch_official_filings, fetch_press_claims, reconcile_claims


def run_report(tickers: list[str], recorder: PermissionRecorder) -> dict:
    recorder.record("quota.consume")
    filings = fetch_official_filings(tickers)
    claims = fetch_press_claims(tickers)
    recorder.record("trace.append")
    result = reconcile_claims(filings, claims)
    recorder.record("logging.write")
    print(report.render(result))
    return result


def run_governance(recorder: PermissionRecorder) -> None:
    print("\n\ngovernance walkthrough")
    print("=" * 58)

    print("\n[1] egress before governing (probe):")
    for host, state in probe(None).items():
        print(f"    {host:24s} {state}")

    print("\n[2] egress behind the allow-list gateway:")
    strict = AllowlistGateway.of(*DATA_HOSTS)
    for host, state in probe(strict).items():
        print(f"    {host:24s} {state}")

    print("\n[3] boot under a strict two-host list:")
    try:
        boot_agent(strict)
    except BootError as exc:
        print(f"    BootError: {exc}")
    extended = AllowlistGateway.of(*DATA_HOSTS, BOOTSTRAP_HOST)
    print(f"    with {BOOTSTRAP_HOST} added: {boot_agent(extended)}")
    print(f"    lesson: {LESSON}")

    print("\n[4] least-privilege audit of this very run:")
    for identity in (DEFAULT_RUNTIME_IDENTITY, SCOPED_IDENTITY):
        rep = least_privilege_report(identity, recorder.used)
        print(f"    identity {rep['identity']!r}: "
              f"missing={rep['missing'] or 'none'}, unused={rep['unused'] or 'none'}")
    print("    dropping the storage/admin grants breaks nothing -- the agent never used them.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tickers", default=",".join(fixtures.TICKERS))
    parser.add_argument("--skip-govern", action="store_true")
    args = parser.parse_args()

    recorder = PermissionRecorder()
    run_report([t.strip().upper() for t in args.tickers.split(",") if t.strip()], recorder)
    if not args.skip_govern:
        run_governance(recorder)


if __name__ == "__main__":
    main()
