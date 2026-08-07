"""Accuracy cross-check: our tech corpus vs. an independent community dataset.

Phase 2 of .features/technology_corpus.md, the "80/20" automated audit. The
ingest (`test_tech_ingest.py`) proves we parse the wiki *consistently*; this
proves the *data* agrees with a second, independently maintained source — the
AsyncTI4 map-generator bot's technology data, vendored as a fixture in
``core/tests/fixtures/tech_crosscheck/``.

Why this catches real errors that the ingest tests cannot: the two sources are
independent (different maintainers, different format), and AsyncTI4 encodes each
tech's prerequisite *colours* (``requirements``: G/B/Y/R). So a disagreement on
prerequisites or colour is a genuine data error in one source, not a parsing
quirk of ours. When first run, this cross-check found five real bugs in our
corpus (dropped colourless/badge-inside faction techs, dropped Council Keleres
techs, a junk "Level 0" record, and DS unit upgrades captured at the wrong
level) — all since fixed.

Offline and deterministic: both sides are committed fixtures. Re-vendor the
reference (and revisit KNOWN_NAME_VARIANTS) only when intentionally refreshing.
"""

import json
import re
from pathlib import Path

from django.test import SimpleTestCase

_CORPUS = (
    Path(__file__).resolve().parents[1]
    / "data" / "source" / "tech" / "ti_technologies.json"
)
_REFERENCE = (
    Path(__file__).resolve().parent
    / "fixtures" / "tech_crosscheck" / "asyncti4_technologies.json"
)

# AsyncTI4 encodes prerequisites as colour letters; map to our colour names.
_REQ_LETTER = {"G": "biotic", "B": "propulsion", "Y": "cybernetic", "R": "warfare"}
_REF_TYPE = {
    "BIOTIC": "biotic", "CYBERNETIC": "cybernetic", "PROPULSION": "propulsion",
    "WARFARE": "warfare", "UNITUPGRADE": "unit_upgrade",
}

# Same tech, different spelling between the two community sources. Each is a
# real, verified equivalence — a singular/plural or a spelling variant — not a
# corpus error, so they are reconciled rather than flagged. Ours -> theirs.
# (We keep the FFG-wiki spelling because the wiki is our declared source.)
KNOWN_NAME_VARIANTS = {
    "Emergency Mobilization Protocols": "Emergency Mobilization",
    "Indoctrination Team": "Indoctrination Teams",
    "Spacial Conduit Cylinder": "Spatial Conduit Cylinders",
    "Vector Program": "Vector Programs",
}

# AsyncTI4 placeholder rows that are not real techs. They are all wrapped in
# "???" (e.g. "???_NULL_REFERENCE_???"); match only that, so a real tech whose
# name merely contains those letters ("Nullification Field") is not dropped.
_REF_JUNK = re.compile(r"\?\?\?")


def _norm(name: str) -> str:
    """Join key: case/space/punctuation-insensitive, Omega-insensitive."""
    return re.sub(r"[^a-z0-9]+", "", name.replace("Ω", "").replace("Omega", "").lower())


def _decode_requirements(req: str | None) -> list[str]:
    return sorted(_REQ_LETTER[c] for c in (req or "") if c in _REQ_LETTER)


class TechCrossCheckTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ours = json.loads(_CORPUS.read_text(encoding="utf-8"))["technologies"]
        ref = json.loads(_REFERENCE.read_text(encoding="utf-8"))["technologies"]
        cls.ref = [t for t in ref if not _REF_JUNK.search(t["name"])]
        # First occurrence wins (the reference has no meaningful duplicates).
        cls.ref_by_norm = {}
        for t in cls.ref:
            cls.ref_by_norm.setdefault(_norm(t["name"]), t)
        cls.our_by_norm = {_norm(t["name"]): t for t in cls.ours}

    def _ref_for(self, ours_tech):
        """The reference row matching one of our techs, honoring known variants."""
        variant = KNOWN_NAME_VARIANTS.get(ours_tech["name"])
        key = _norm(variant) if variant else _norm(ours_tech["name"])
        return self.ref_by_norm.get(key)

    def test_prerequisites_match_independent_source(self):
        # The headline check: prerequisite COLOURS agree with a source that
        # encodes them independently. This is what validates the badge-vs-prereq
        # positional rule across the whole corpus, not just spot-checks.
        mismatches = []
        for t in self.ours:
            if "Ω" in t["name"]:
                continue  # reference doesn't split Omega revisions
            r = self._ref_for(t)
            if not r:
                continue
            ours_pre = sorted(t["prerequisites"])
            ref_pre = _decode_requirements(r.get("requirements"))
            if ours_pre != ref_pre:
                mismatches.append(f"{t['name']}: ours={ours_pre} ref={ref_pre}")
        self.assertEqual(mismatches, [], "prerequisite disagreements:\n" + "\n".join(mismatches))

    def test_colors_match_independent_source(self):
        mismatches = []
        for t in self.ours:
            if t["color"] is None:
                continue  # colourless faction techs (Valefar Assimilator)
            r = self._ref_for(t)
            if not r:
                continue
            ref_colors = {_REF_TYPE.get(x) for x in r.get("types", [])}
            if t["color"] not in ref_colors:
                mismatches.append(f"{t['name']}: ours={t['color']} ref={sorted(ref_colors)}")
        self.assertEqual(mismatches, [], "colour disagreements:\n" + "\n".join(mismatches))

    def test_no_reference_tech_is_missing_from_our_corpus(self):
        # Completeness: every real tech in the independent source is present in
        # ours (modulo the documented naming variants). Catches dropped cards —
        # which is exactly how the Keleres and colourless-faction bugs surfaced.
        variant_targets = {_norm(v) for v in KNOWN_NAME_VARIANTS.values()}
        missing = [
            t["name"]
            for t in self.ref
            if _norm(t["name"]) not in self.our_by_norm
            and _norm(t["name"]) not in variant_targets
        ]
        self.assertEqual(missing, [], "techs in the reference but not our corpus:\n" + "\n".join(missing))

    def test_no_unexpected_extra_techs(self):
        # The reverse: anything in ours but not the reference should be a known
        # variant or an Omega revision (which the reference doesn't split out).
        # A new name here means a parse artifact or a scope drift to investigate.
        variant_sources = {_norm(k) for k in KNOWN_NAME_VARIANTS}
        extras = []
        for t in self.ours:
            n = _norm(t["name"])
            if n in self.ref_by_norm or n in variant_sources or "Ω" in t["name"]:
                continue
            extras.append(t["name"])
        self.assertEqual(extras, [], "techs in our corpus but not the reference:\n" + "\n".join(extras))

    def test_known_variants_stay_real(self):
        # Guard the allowlist itself: every documented variant must still exist on
        # both sides. If a rename makes one stale, this fails instead of silently
        # masking a future mismatch.
        for ours_name, ref_name in KNOWN_NAME_VARIANTS.items():
            self.assertIn(_norm(ours_name), self.our_by_norm, f"variant gone from ours: {ours_name}")
            self.assertIn(_norm(ref_name), self.ref_by_norm, f"variant gone from ref: {ref_name}")
