"""Management command: build the FTS5 retrieval index (rules + technology).

Reads the vendored corpora (``core/data/source/lrr/lrr_rules.json`` and
``core/data/source/tech/ti_technologies.json``) and writes a single standalone
SQLite FTS5 index (``core/data/index/ti_fts.sqlite3``). The index is a build
artifact — rebuild it whenever a corpus changes, and at deploy time (cheap, like
``collectstatic``). It is not the app database.

    python manage.py build_rules_index
"""

import os

from django.core.management.base import BaseCommand

from core.service.rules_index import INDEX_PATH, build_index, default_sources


class Command(BaseCommand):
    help = "Build the FTS5 retrieval index from the vendored rules + tech corpora."

    def add_arguments(self, parser):
        parser.add_argument("--out", default=str(INDEX_PATH),
                            help="Output index path (default: core/data/index/ti_fts.sqlite3).")

    def handle(self, *args, **options):
        # Building only reads JSON + writes a standalone sqlite file; skip the
        # import-time reset_database() side effect.
        os.environ.setdefault("SKIP_DB_STARTUP", "1")

        stats = build_index(default_sources(), options["out"])
        self.stdout.write(self.style.SUCCESS(f"Built retrieval index: {stats['index_path']}"))
        by_kind = ", ".join(f"{k}: {v}" for k, v in sorted(stats["by_kind"].items()))
        versions = ", ".join(f"{k}={v}" for k, v in sorted(stats["versions"].items()))
        self.stdout.write(f"  chunks: {stats['chunks']}  ({by_kind})")
        self.stdout.write(f"  source versions: {versions}")
