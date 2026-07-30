# Site Capacity Upgrade — Decision Engine

Automates the RNP → Transmission → Power (→ Civil works) approval chain that an
engineer currently runs by hand across spreadsheets and email threads.

Given a site record, it returns `APPROVED`, `REJECTED` or `NEEDS_REVIEW`, the
reason for that decision, and any prerequisite work that must happen first.

```
$ echo '{"site_id":"SITE-1042","site_type":"rooftop","current_load_pct":92,
         "spectrum_available":true,"backhaul_capacity_mbps":450,
         "backhaul_required_mbps":600,"power_headroom_kw":3.2,
         "power_required_kw":2.8}' | site-upgrade
```

```json
{
  "site_id": "SITE-1042",
  "decision": "NEEDS_REVIEW",
  "reasons": [
    "[transmission] Backhaul provides 450.0 Mbps but 720.0 Mbps is needed (600.0 Mbps + 20.0% spare); short by 270.0 Mbps.",
    "[power] Power headroom 3.2 kW is within 5.0% of the 3.22 kW requirement; an energy engineer should confirm."
  ],
  "prerequisites": [
    "Backhaul upgrade to at least 720.0 Mbps (+270.0 Mbps) before the capacity upgrade goes live."
  ],
  "checks": [ ... full evidence for every check ... ]
}
```

---

## How to run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# one site
site-upgrade samples/site.json

# a batch (JSON, JSON array, or JSON Lines) with a decision count
site-upgrade samples/sites.jsonl --summary

# the same data under a different operator's ruleset
site-upgrade samples/sites.jsonl -r config/operator_beta.yaml --summary

pytest                 # 59 tests
make demo              # runs both rulesets side by side
```

**As a library** — this is the call an API handler would make:

```python
from site_upgrade import DecisionEngine, load_ruleset

engine = DecisionEngine(load_ruleset("config/operator_default.yaml"))
result = engine.assess(payload).to_dict()
```

**Docker**

```bash
docker build -t site-upgrade-engine .
docker run --rm -i site-upgrade-engine < samples/sites.jsonl
```

**Exit codes** — `0` all assessed · `1` a record could not be parsed · `2`
config error · `3` something was `REJECTED` (only with `--strict`). This makes
the CLI usable as a batch step without anyone parsing stdout for keywords.

---

## Design

```
site_upgrade/
  models.py      frozen value objects: SiteInput, CheckResult, Assessment
  registry.py    name -> check function; the seam config plugs into
  config.py      ruleset loading + validation (fails fast, at startup)
  checks/        one module per check; pure functions, no I/O, no knowledge of each other
  engine.py      orchestration: ordering, short-circuit, aggregation
  cli.py         thin I/O shell
config/*.yaml    every threshold and every site-type rule
```

Three deliberate separations:

**Domain knowledge lives in `checks/`.** Each check is a pure function
`(SiteInput, params) -> CheckResult`. It never decides what its failure *means*
for the overall process — it just reports what it found, with the evidence.

**Policy lives in YAML.** Thresholds, which checks apply to which site type,
the order they run in, and what a failure implies are all configuration. There
is not a single threshold constant or `if site_type == "greenfield"` in the
Python. `config/operator_beta.yaml` exists to prove this: same code, same input
data, different decisions.

**The engine only knows mechanics.** It runs the profile in order, applies each
check's configured `on_fail` action, and aggregates. It knows nothing about
spectrum or kilowatts, so a new check never requires editing it.

### Adding a new check (the extensibility test)

```python
# checks/fibre_readiness.py
@register_check("fibre_readiness")
def fibre_readiness(site, params):
    ...
```

```yaml
checks:
  fibre_readiness:
    on_fail: flag_prerequisite
    params: { min_cores_free: 2 }
site_type_profiles:
  greenfield:
    checks: [rnp, transmission, fibre_readiness, power]
```

New module + config entry. No change to `engine.py`, `models.py` or the CLI.

### How the checks interact

The brief notes the checks are *not* independent, so that relationship is
declared per check rather than hardcoded:

| `on_fail` | Meaning | Default use |
|---|---|---|
| `stop` | Hard stop → `REJECTED`, remaining checks skipped | RNP, Power |
| `flag_prerequisite` | Continue, record prerequisite work | Transmission, Civil works |
| `escalate` | Continue, downgrade to `NEEDS_REVIEW` | (used by the beta operator for Power) |

Final decision precedence is `REJECTED` > `NEEDS_REVIEW` > `APPROVED`, so a
later pass can never mask an earlier problem.

---

## Assumptions

The brief left several things open. Each of these is a judgement call, and each
is configurable so an operator can overrule it.

1. **"Approved with a prerequisite" is `APPROVED`, not a fourth state.** The
   output has only the three required decisions; the conditions ride along in a
   `prerequisites` array. Adding a real `APPROVED_WITH_PREREQUISITES` state
   would be a one-line change, but I did not want to invent an output value the
   brief did not ask for.

2. **A borderline value is not a decision.** Every numeric check has a
   `borderline_band_pct`; a value inside that band of the threshold returns
   `NEEDS_REVIEW` instead of silently passing or failing. This is what the brief
   means by "a threshold is borderline". It is also why the sample record lands
   in review: 3.2 kW headroom against a 3.22 kW requirement (2.8 + 15% margin)
   is too close to call automatically. Set the band to `0` to disable it.

3. **Missing data is never treated as a pass.** Any absent or non-numeric
   required field returns `NEEDS_REVIEW` naming the missing fields. The safe
   default for an automated approval is always "ask a human".

4. **Thresholds are margins, not raw minimums.** Transmission requires
   `required × (1 + spare%)`, power requires `required × (1 + margin%)` — a link
   that exactly meets today's requirement with no headroom is not a pass.

5. **RNP failure stops everything; power failure also stops.** RNP is explicit
   in the brief. I extended `stop` to power because energising equipment the
   supply cannot carry is a safety issue rather than something to flag and
   proceed with. The beta ruleset shows an operator disagreeing with me by
   changing one line to `escalate`.

6. **Civil works is a normal check, gated by the site-type profile** — it runs
   for `greenfield` and `indoor` in the default ruleset. It is not applicable
   (a pass) when `new_cabinet_required` is false.

7. **Unknown site types go to review**, not to a default profile — a site type
   nobody configured is exactly the situation where an automated approval is
   most dangerous. Configurable via `unknown_site_type` (`review` /
   `default_profile` / `error`); the beta ruleset uses the fallback instead.

8. **Unknown input fields are kept, not rejected.** The brief says more fields
   will appear; `SiteInput` stores them so a future check can read them without
   any schema change here.

9. **A crashing check cannot approve or reject a site.** Any unexpected
   exception inside a check is caught, logged with a stack trace, and converted
   to `NEEDS_REVIEW` for that check. One buggy or newly added check degrades the
   answer instead of taking the service down or, worse, quietly approving.

10. **Field names kept as given.** I only *added* names (`new_cabinet_required`,
    `available_floor_space_sqm`) for the civil works check, since the brief did
    not supply any.

---

## What I'd do differently with more time

**Correctness / safety**

- **Schema validation on input** (Pydantic or JSON Schema) with units and sane
  ranges — right now a `current_load_pct` of `9200` is accepted as a number.
  I kept the dependency list to PyYAML alone for a take-home.
- **Ruleset schema validation** — `config.py` validates structure by hand. A
  declared schema would catch typos in `params` keys, which today fall back to
  defaults silently. This is the weakest point in the current design.
- **Property-based tests** (Hypothesis) around threshold boundaries; the
  hand-written boundary cases are good but not exhaustive.

**Production readiness**

- **HTTP surface** — a FastAPI app with `POST /assessments` calling
  `DecisionEngine.assess`. The engine is already stateless and framework-free,
  so this is a thin adapter, not a refactor.
- **Structured JSON logging with a correlation ID** per assessment, and metrics
  (decisions by outcome, by reason code, check latency). Reason codes are
  already stable and machine-readable specifically so they can be aggregated —
  "what is our top rejection cause this quarter" should be a dashboard query.
- **Ruleset versioning and audit trail.** The ruleset name and version are
  already stamped on every assessment; the missing half is persisting decisions
  with the config content hash so an old decision can be reproduced exactly.
  For a process that gates capital spend, this matters more than the logic.
- **Config delivery and rollout** — today the ruleset is a file. In production
  it wants a review/approve workflow, and ideally a dry-run mode that replays
  historical sites through a proposed ruleset and diffs the decisions before it
  goes live.

**Product**

- **Feed the checks from the source systems** rather than a JSON payload —
  adapters onto the RNP planning tool, the transmission inventory, and the
  power/asset database, so no one assembles the input by hand.
- **Confidence-graded review queues** — `NEEDS_REVIEW` currently means one
  thing. Distinguishing "missing data" (fix the data) from "borderline"
  (engineering judgement) would route work to the right team.
- **Explanation ordering** — reasons are emitted in check order; a human triaging
  a queue would rather see the blocking reason first.

---

## Not included, by design

No UI, no database, no ML, no API server — all explicitly out of scope in the
brief. The engine is a library with a CLI in front of it, structured so that an
API is an adapter rather than a rewrite.
