#!/usr/bin/env python3
"""Generate the promptfoo rules test cases from the single golden question list.

The Tier A retrieval eval and the Tier B promptfoo answer eval must share ONE
curated question source: ``core/data/eval/rules_golden.json``. This script turns
each golden entry into a promptfoo test case (``question`` + ``expected_rule_ids``
as vars) written to ``evals/cases/rules.yaml``. The assertions themselves live in
the promptfoo config's ``defaultTest`` (structural + cited-rules), so cases carry
only data, never duplicated logic.

Re-run whenever the golden set changes:

    python scripts/build_promptfoo_rules_cases.py

The output file is generated; edit the golden set, not rules.yaml.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

_ROOT = Path(__file__).resolve().parent.parent
GOLDEN_PATH = _ROOT / "core" / "data" / "eval" / "rules_golden.json"
TECH_GOLDEN_PATH = _ROOT / "core" / "data" / "eval" / "tech_golden.json"
OUT_PATH = _ROOT / "evals" / "cases" / "rules.yaml"

_HEADER = (
    "# GENERATED FILE — do not edit by hand.\n"
    "# Sources: core/data/eval/rules_golden.json + tech_golden.json (the curated\n"
    "# question lists shared with the Tier A retrieval evals). Regenerate with:\n"
    "#     python scripts/build_promptfoo_rules_cases.py\n"
    "#\n"
    "# Assertions live in defaultTest in promptfooconfig.rules.yaml (structural\n"
    "# pipeline_schema + cited_rules); each case here carries only its question and\n"
    "# the expected identifiers (LRR rule_ids or technology card names) the grounded\n"
    "# answer should cite. cited_rules asserts set-membership, so names work like ids.\n\n"
)


def build_cases(golden: dict) -> list[dict]:
    cases = []
    for c in golden["cases"]:
        cases.append(
            {
                "description": f"{c['id']}: {c['question']}",
                "vars": {
                    "question": c["question"],
                    # Pipe-joined string, NOT a YAML list: promptfoo expands a
                    # list-valued var into a Cartesian product of test cases (and
                    # unwraps a single-element list to a bare string). A pipe (not
                    # a space) is the delimiter because technology card names
                    # contain spaces ("Gravity Drive") — splitting on space would
                    # shred them. cited_rules.py splits on the pipe back into ids.
                    "expected_rule_ids": " | ".join(c["expected_rule_ids"]),
                    # In-corpus golden questions expect a grounded answer; a case
                    # may set "grounded": false to assert the ungrounded path.
                    "grounded_expected": bool(c.get("grounded", True)),
                },
            }
        )
    return cases


def main() -> int:
    cases = []
    for path in (GOLDEN_PATH, TECH_GOLDEN_PATH):
        cases.extend(build_cases(json.loads(path.read_text(encoding="utf-8"))))
    # Guard the shared-source invariant: a duplicate id across the two golden sets
    # would collide as a promptfoo case description.
    ids = [c["description"].split(":", 1)[0] for c in cases]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise SystemExit(f"duplicate golden case ids across sources: {sorted(dupes)}")
    body = yaml.safe_dump(cases, sort_keys=False, allow_unicode=True, default_flow_style=False)
    OUT_PATH.write_text(_HEADER + body, encoding="utf-8")
    print(
        f"Wrote {OUT_PATH} — {len(cases)} cases "
        f"({GOLDEN_PATH.name} + {TECH_GOLDEN_PATH.name})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
