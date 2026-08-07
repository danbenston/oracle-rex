"""Technology retrieval over the combined FTS index (Phases 3 and 6).

Everything here runs against the *combined* (rules + tech) index that production
actually builds, offline and deterministic from the committed corpora.

Proves, together:
  1. Tech is retrievable — a named-tech question lands on its chunk, carrying the
     structured facts (prerequisites, unit stats) as searchable text.
  2. **The tech retrieval eval (Phase 6):** a golden set of tech questions clears
     recall@k / MRR floors, so tech chunks surface even competing with ~600 LRR
     chunks. This is the tech analogue of the LRR retrieval eval.
  3. Adding ~160 tech chunks does not degrade LRR retrieval. Because BM25's term
     statistics are global to one index, more chunks shift every query's scores;
     the plan flags this as a blocker, so we assert the LRR golden set still
     clears its recall floor on the combined index — not an LRR-only one.
"""

import json
import statistics
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from core.service.rules_index import (
    SOURCE_PATH,
    build_index,
    default_sources,
    lrr_source,
    retrieve,
    tech_source,
)

_EVAL_DIR = SOURCE_PATH.parents[2] / "eval"
_LRR_GOLDEN_PATH = _EVAL_DIR / "rules_golden.json"
_TECH_GOLDEN_PATH = _EVAL_DIR / "tech_golden.json"

# LRR floor: must match test_rules_retrieval.py — the combined index may not
# retrieve LRR rules any worse than the rules-only index does.
RECALL_AT_8_FLOOR = 0.97

# Tech floors: observed recall@5/@8 = 1.00 and MRR = 1.00 on the combined index
# (every case ranks 1-3). Floors sit below that so a minor BM25/corpus shift is
# tolerated while a real retrieval regression fails CI.
TECH_RECALL_AT_5_FLOOR = 0.90
TECH_RECALL_AT_8_FLOOR = 0.95
TECH_MRR_FLOOR = 0.85


class TechRetrievalTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._tmp = tempfile.mkdtemp(prefix="tech-retrieval-")
        cls.index = Path(cls._tmp) / "ti_fts.sqlite3"
        cls.stats = build_index(default_sources(), cls.index)
        cls.tech_cases = json.loads(_TECH_GOLDEN_PATH.read_text(encoding="utf-8"))["cases"]
        cls.corpus_ids = {
            t["name"]
            for t in json.loads(tech_source().path.read_text(encoding="utf-8"))["technologies"]
        }

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls._tmp, ignore_errors=True)
        super().tearDownClass()

    def _retrieve(self, q, k=8):
        return retrieve(q, k=k, index_path=self.index)

    def _first_hit_rank(self, case, k):
        ids = [r.rule_id for r in self._retrieve(case["question"], k=k)]
        for i, rid in enumerate(ids, 1):
            if rid in case["expected_rule_ids"]:
                return i
        return None

    def _tech_recall_at(self, k):
        hits = sum(1 for c in self.tech_cases if self._first_hit_rank(c, k) is not None)
        return hits / len(self.tech_cases)

    def _tech_mrr(self, kmax=10):
        total = sum(1.0 / r for c in self.tech_cases if (r := self._first_hit_rank(c, kmax)))
        return total / len(self.tech_cases)

    # --- the index holds both corpora --------------------------------------

    def test_index_contains_rules_and_technology_chunks(self):
        by_kind = self.stats["by_kind"]
        self.assertGreater(by_kind.get("technology", 0), 140)
        self.assertGreater(by_kind.get("rule", 0), 400)
        self.assertIn("lrr", self.stats["versions"])
        self.assertIn("tech", self.stats["versions"])

    # --- tech is retrievable ------------------------------------------------

    def test_named_tech_question_retrieves_that_tech(self):
        hits = self._retrieve("what does gravity drive do")
        self.assertTrue(hits)
        top = hits[0]
        self.assertEqual(top.rule_id, "Gravity Drive")
        self.assertEqual(top.kind, "technology")

    def test_unit_upgrade_stats_are_retrievable_as_text(self):
        # The whole reason for rendering stats into the chunk text: a stat
        # question must be able to reach the chunk that knows the numbers.
        hits = self._retrieve("carrier II capacity cost")
        names = [h.rule_id for h in hits]
        self.assertIn("Carrier II", names)
        carrier = next(h for h in hits if h.rule_id == "Carrier II")
        self.assertIn("capacity 6", carrier.text)

    def test_tech_prerequisites_are_in_the_chunk_text(self):
        hits = self._retrieve("gravity drive prerequisites")
        top = next(h for h in hits if h.rule_id == "Gravity Drive")
        self.assertIn("propulsion", top.text.lower())

    def test_tech_rule_id_is_the_name_not_a_number(self):
        # Citations key on rule_id; a tech's is its name, which can never collide
        # with an LRR "N.M" id.
        hits = self._retrieve("plasma scoring")
        self.assertTrue(any(h.rule_id == "Plasma Scoring" for h in hits))

    # --- tech retrieval eval (Phase 6) -------------------------------------

    def test_tech_golden_set_integrity(self):
        self.assertGreaterEqual(len(self.tech_cases), 15)
        ids = [c["id"] for c in self.tech_cases]
        self.assertEqual(len(ids), len(set(ids)), "duplicate tech golden case ids")
        missing = [
            rid for c in self.tech_cases
            for rid in c["expected_rule_ids"] if rid not in self.corpus_ids
        ]
        self.assertEqual(missing, [], f"golden expects techs absent from corpus: {missing}")

    def test_tech_recall_at_5(self):
        r = self._tech_recall_at(5)
        self.assertGreaterEqual(r, TECH_RECALL_AT_5_FLOOR, f"tech recall@5 regressed to {r:.3f}")

    def test_tech_recall_at_8(self):
        r = self._tech_recall_at(8)
        self.assertGreaterEqual(r, TECH_RECALL_AT_8_FLOOR, f"tech recall@8 regressed to {r:.3f}")

    def test_tech_mrr(self):
        m = self._tech_mrr()
        self.assertGreaterEqual(m, TECH_MRR_FLOOR, f"tech MRR regressed to {m:.3f}")

    # --- LRR retrieval is not degraded by the tech chunks ------------------

    def test_lrr_recall_holds_on_the_combined_index(self):
        golden = json.loads(_LRR_GOLDEN_PATH.read_text(encoding="utf-8"))
        cases = golden["cases"] if isinstance(golden, dict) else golden
        hit = 0
        for case in cases:
            expected = set(case["expected_rule_ids"])
            got = {r.rule_id for r in self._retrieve(case["question"], k=8)}
            if expected & got:
                hit += 1
        recall = hit / len(cases)
        self.assertGreaterEqual(
            recall, RECALL_AT_8_FLOOR,
            f"combined-index recall@8 {recall:.3f} < floor {RECALL_AT_8_FLOOR} "
            "— adding tech chunks degraded LRR retrieval",
        )

    def test_a_rules_question_still_returns_rules_not_tech(self):
        # Sanity: tech chunks don't crowd out rules on a pure rules question.
        hits = self._retrieve("can I retreat from space combat", k=8)
        self.assertTrue(any(h.kind in ("rule", "topic_intro") for h in hits))


class TechSourceHelpersTest(SimpleTestCase):
    def test_default_sources_is_lrr_plus_tech(self):
        labels = {s.label for s in default_sources()}
        self.assertEqual(labels, {"lrr", "tech"})

    def test_source_constructors_point_at_vendored_corpora(self):
        self.assertTrue(lrr_source().path.name.endswith("lrr_rules.json"))
        self.assertTrue(tech_source().path.name.endswith("ti_technologies.json"))
