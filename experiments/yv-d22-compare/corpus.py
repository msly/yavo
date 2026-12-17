"""Reuse the D21 bounded differential runner; pin old source to D21 here."""
import importlib.util
from pathlib import Path

runner = Path(__file__).resolve().parents[1] / 'yv-d21-fields' / 'corpus.py'
spec = importlib.util.spec_from_file_location('d21_corpus', runner)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.BASE = '8874d59d8437f64a7213f9f8c6ac244633ed5b61'
m.TREE = m.BASE + ':selfhost/tests'
raise SystemExit(m.main())
