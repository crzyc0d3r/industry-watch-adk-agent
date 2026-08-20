"""Render the weekly gap report as plain text. Pure formatting, no logic."""

from __future__ import annotations

FLAG = {"AHEAD_OF_FILING": " <-- GAP", "NO_FILING_SUPPORT": " <-- UNVERIFIED", "IN_LINE": ""}


def render(result: dict) -> str:
    lines = [f"industry-watch weekly report  ({result['week']})",
             "=" * 58]
    by_ticker: dict[str, list[dict]] = {}
    for v in result["verdicts"]:
        by_ticker.setdefault(v["ticker"], []).append(v)

    for ticker in sorted(by_ticker):
        gaps = result["gap_counts"].get(ticker, 0)
        status = f"{gaps} gap(s) flagged" if gaps else "no gaps"
        lines.append(f"\n{ticker}  --  {status}")
        for v in by_ticker[ticker]:
            lines.append(f"  [{v['verdict']}]{FLAG[v['verdict']]}")
            lines.append(f"      {v['headline']}  ({v['source']}, credibility: {v['credibility']})")
            lines.append(f"      {v['detail']}")

    lines.append("\nData-quality notes")
    lines.append("-" * 58)
    if result["data_quality_notes"]:
        for note in result["data_quality_notes"]:
            lines.append(f"  * {note}")
    else:
        lines.append("  (none)")
    return "\n".join(lines)
