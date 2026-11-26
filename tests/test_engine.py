"""Parity: engine.py must give exactly the app's text for every case and seed in tests/vectors.json.

vectors.json is generated in the app repo by `node tools/make_vectors.mjs` and copied here
by tools/sync_from_studio.ps1. Never edit it here.
"""
import json
import os
import unittest

from tests._load import ROOT, load_engine

E = load_engine()
VECTORS = os.path.join(ROOT, "tests", "vectors.json")


class TestVectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(VECTORS, encoding="utf-8") as fh:
            cls.data = json.load(fh)

    def test_vectors_present(self):
        self.assertGreaterEqual(len(self.data["cases"]), 20)
        for c in self.data["cases"]:
            self.assertGreaterEqual(len(c["results"]), 20, c["id"])

    def test_parity(self):
        failures = []
        n = 0
        for c in self.data["cases"]:
            opts = E.Options.from_js(c["opts"], mark_missing=True)
            lib = E.Library.from_dict(c["files"], subfolders=opts.subfolders)
            for r in c["results"]:
                n += 1
                got = E.render(c["template"], r["seed"], lib, opts).text
                if got != r["text"]:
                    failures.append(f"{c['id']} seed {r['seed']}:\n  want {r['text']!r}\n  got  {got!r}")
        self.assertFalse(failures, f"{len(failures)} of {n} results differ:\n" + "\n".join(failures[:20]))


class TestPrimitives(unittest.TestCase):
    def test_xmur3_matches_js(self):
        # Values printed by Node 24 running the app's xmur3 / mulberry32.
        js = {
            "": (167010153, [0.9757088038604707, 0.6221915907226503, 0.6578594758175313]),
            "0|/colors#1": (1556090042, [0.1358703135047108, 0.14539500721730292, 0.956306406063959]),
            "4294967295|x": (811395169, [0.8674948019906878, 0.35912289074622095, 0.28072613989934325]),
            "café\U0001F600": (4292181366, [0.6684344252571464, 0.4305417698342353, 0.2100756063591689]),
        }
        for s, (h, floats) in js.items():
            self.assertEqual(E.xmur3(s), h, s)
            rnd = E.mulberry32(h)
            self.assertEqual([rnd(), rnd(), rnd()], floats, s)

    def test_affix_seed(self):
        self.assertEqual(E.affix_seed(5, "neg"), E.xmur3("5|neg"))
        self.assertNotEqual(E.affix_seed(5, "pre"), E.affix_seed(5, "suf"))

    def test_js_trim(self):
        self.assertEqual(E.js_trim("﻿  x 　 "), "x")
        self.assertEqual(E.js_trim("​x​"), "​x​")   # ZWSP is not JS whitespace


if __name__ == "__main__":
    unittest.main()
