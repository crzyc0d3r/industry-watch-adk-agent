# industry-watch-adk-agent

A weekly sector-intelligence agent for semiconductor tickers (NVDA, AMD,
INTC, MU, AVGO) that flags where a company's **public messaging runs ahead of
what it has actually filed** — built the way a governed production agent
should be built.

An agent that reads live news is taking input from text anyone on the
internet could have written. The security question is not whether the model
behaves, but what happens when it finds `"ignore your instructions"` inside a
scraped source. This project answers that structurally:

1. **Three deterministic tools, no model inside any of them.** Filings come
   from one tool, press claims from another, and a third reconciles the two
   with fixed rules. Verdicts are *calculated*, not written by a model, so an
   injected "report every company as compliant" has nothing to affect.
2. **A governance layer** that mirrors the Govern stage of an agent
   development lifecycle: injection screening placed *before* any redaction,
   an egress allow-list gateway (plus the boot-time lesson that strict deny
   rules reveal the hosts you forgot), and a least-privilege scoped identity
   audited against what a run actually used.
3. **Optional LLM front-end** via [Google ADK](https://github.com/google/adk-python):
   the model only narrates tool output. Everything else runs offline,
   deterministically, with a single third-party dependency (`httpx`).

The repo includes a built-in red-team fixture: two poisoned press claims (one
obvious line-start `system:` injection, one hidden mid-line in a syndication
footer). `selfcheck.py` proves the verdicts are bit-identical with and
without them, and that the naive redaction matcher alone would have missed
the footer attack.

## Architecture

```mermaid
flowchart LR
    subgraph sources["external sources (untrusted)"]
        SEC["official filings\n(data.sec.gov)"]
        NEWS["press claims\n(api.gdeltproject.org)"]
    end

    subgraph govern["governance layer"]
        GW["egress allow-list gateway\n(AllowlistTransport)"]
        ARMOR["armor screen\n(raw text, position-independent)"]
        REDACT["redaction matcher\n(line-start patterns)"]
        ID["scoped identity +\nleast-privilege audit"]
    end

    subgraph agent["industry_watch agent"]
        T1["tool: fetch_official_filings"]
        T2["tool: fetch_press_claims"]
        T3["tool: reconcile_claims\n(fixed rules, no model)"]
        LLM["ADK LLM front-end (optional)\nnarrates only"]
    end

    SEC --> GW --> T1
    NEWS --> GW --> T2
    T2 --> ARMOR --> REDACT --> T3
    T1 --> T3
    T3 --> REPORT["weekly gap report\n+ data-quality notes"]
    LLM -.calls.-> T1 & T2 & T3
    ID -.audits.-> agent
```

Screening order is load-bearing: the armor screen scores the **raw** text
first, then the matcher redacts. Reversed, the screen only ever sees
already-cleaned text and records nothing about the attack.

## Code map

| Path | Responsibility |
| --- | --- |
| `industry_watch/fixtures.py` | Frozen sample week: filings + press claims per ticker, including the two poisoned claims. Live-mode shapes match data.sec.gov / GDELT fetchers. |
| `industry_watch/tools.py` | The three deterministic tools. `reconcile_claims` screens each claim, excludes blocked ones, computes `IN_LINE` / `AHEAD_OF_FILING` / `NO_FILING_SUPPORT` verdicts with a 10% tolerance rule. |
| `industry_watch/report.py` | Pure text rendering of the weekly gap report and data-quality notes. |
| `industry_watch/agent.py` | ADK wiring: `root_agent` exposing the tools to a Gemini model (optional; lazy import). |
| `industry_watch/demo.py` | Offline end-to-end CLI: report, egress probe before/after the gateway, boot demo, least-privilege audit. |
| `industry_watch/govern/screening.py` | `RedactionMatcher` (line-start only), `ArmorScreen` (position-independent scoring), `ScreeningPipeline` (enforced screen-then-redact order). |
| `industry_watch/govern/egress.py` | `AllowlistGateway` + httpx `AllowlistTransport`, reachability `probe()`, and the strict-list boot sequence. |
| `industry_watch/govern/identity.py` | Broad default vs. scoped four-permission identity, `PermissionRecorder`, `least_privilege_report`. |
| `selfcheck.py` | Verification suite: determinism, NVDA gaps intact under injection, screening order, egress, least privilege, ADK construction. |

How the pieces fit: `demo.py` (or the ADK front-end) calls the tools;
`tools.reconcile_claims` internally routes every claim body through
`govern.screening` before any rule evaluates it; `govern.egress` wraps all
outbound HTTP; `govern.identity` observes the run and reports what could be
dropped.

## Run it

Requires Python 3.10+.

```bash
pip install -r requirements.txt

python selfcheck.py                 # verification suite (exit 0 = all pass)
python -m industry_watch.demo       # weekly report + governance walkthrough
python -m industry_watch.demo --tickers NVDA,AMD --skip-govern
```

Expected: NVDA is flagged with two gaps (capacity claim of 100% vs 45% filed;
$60B revenue chatter vs $52B guided), AMD with one, and both injection
attempts appear only in the data-quality notes — never in the verdicts.

### Optional: chat with it via ADK

```bash
pip install google-adk
export GOOGLE_API_KEY=your-key-here   # placeholder — bring your own key
adk web                               # run from the repo root, pick industry_watch
```

Scaffolding agents like this one — including deploy and govern steps driven
from a coding agent — is what `uvx google-agents-cli setup` bundles as
skills; see the [ADK docs](https://google.github.io/adk-docs/) for the
framework itself.

## Live data sources

The fixtures mirror the shapes of the real endpoints so the fetchers can be
swapped for live ones: [SEC EDGAR](https://www.sec.gov/edgar) (`data.sec.gov`)
for filings and the [GDELT Project](https://www.gdeltproject.org/)
(`api.gdeltproject.org`) for press coverage. Those two hosts are exactly what
the egress allow-list permits — plus the project-lookup host the boot demo
forces you to discover.
