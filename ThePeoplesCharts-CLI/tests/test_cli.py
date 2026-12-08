"""Run with: python -m unittest discover tests"""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from peopleschart import cli
from peopleschart.session import Session
from peopleschart.textparse import parse_input


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.decisions = self.folder / "decisions.json"

    def file(self, name, text):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def run_app(self, *answers):
        """Run the program, typing these answers. Fails if it asks for more than that."""
        queue = iter(answers)

        def fake_input(prompt=""):
            print(prompt)
            try:
                return next(queue)
            except StopIteration:
                raise AssertionError(f"unexpected question: {prompt}") from None

        out = io.StringIO()
        with mock.patch("builtins.input", fake_input), contextlib.redirect_stdout(out):
            code = cli.main(["--decisions", str(self.decisions)])
        self.assertIsNone(next(queue, None), "not every answer was used")
        return code, out.getvalue()


class Terminal(Base):
    def test_files(self):
        a = self.file("sam.txt", "Skyward Bazaar\nMoss & Lantern")
        b = self.file("alex.txt", "Skyward Bazar\nMoss and Lantern")
        code, out = self.run_app("1", "2", f'"{a}"', "nowhere.txt", f"& '{b}'", "",
                                 "2",  # same thing, keep the second name
                                 "", "q")
        self.assertEqual(code, 0)
        self.assertIn("There is no file at that location.", out)
        self.assertIn("=== Duplicates", out)
        chart = out.split("=== Chart")[1]
        self.assertIn("Skyward Baza", chart)
        self.assertEqual(chart.count("Skyward"), 1)
        self.assertEqual(json.loads(self.decisions.read_text())["decisions"][0]["do"], "merge")

    def test_typed_text_with_blank_line_inside(self):
        code, out = self.run_app("2", "2", "Sam", "1. Chess", "", "2. Go", "", "", "", "Go", "Uno", "", "",
                                 "", "q")
        self.assertEqual(code, 0)
        self.assertIn("added Sam: 2 entries", out)
        self.assertIn("added List 2: 2 entries", out)
        self.assertIn("No more possible duplicates", out)
        self.assertRegex(out, r"1 Go\s+2")

    def test_editions_and_export(self):
        rows = [{"platform": "a", "week": week, "rank": rank, "title": title, "artist": "=x"}
                for week, titles in (("W9", "AB"), ("W10", "BC")) for rank, title in enumerate(titles, 1)]
        path = self.file("chart.json", json.dumps(rows))
        out_file = self.folder / "out.csv"
        code, out = self.run_app("1", "", path, "", "", "x", str(out_file), "e", "1", "q")
        self.assertEqual(code, 0)
        self.assertIn("Chart: W10", out)
        self.assertIn("Dropped off: A", out)
        self.assertIn("Chart: W9", out)
        self.assertIn("'=x", out_file.read_text(encoding="utf-8-sig"))

    def test_stopping_early_and_bad_decisions_file(self):
        with mock.patch("builtins.input", side_effect=KeyboardInterrupt), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["--decisions", str(self.decisions)]), 0)
        self.decisions.write_text("not json")
        code, out = self.run_app()
        self.assertEqual(code, 1)
        self.assertEqual(self.decisions.read_text(), "not json")  # left alone

    def test_control_codes_are_not_printed(self):
        self.assertEqual(cli.safe("a\x1b[31mb\x07"), "a[31mb")


class Decisions(Base):
    def session(self, *lists):
        session = Session(self.decisions)
        for number, text in enumerate(lists):
            session.add(parse_input(text, f"list{number}")[0])
        session.rebuild()
        return session

    def titles(self, session):
        return sorted(i["title"] for i in session.items().values())

    def test_merge_name_is_kept_and_remembered(self):
        lists = ("Skyward Bazaar", "Skyward Bazaar\nx", "Skyward Bazar")
        session = self.session(*lists)
        [pair] = session.candidates()
        session.merge(pair["b"], pair["a"])
        self.assertEqual(self.titles(session), ["Skyward Bazar", "x"])
        again = self.session(*lists)
        self.assertEqual(self.titles(again), ["Skyward Bazar", "x"])
        self.assertEqual(again.candidates(), [])
        self.assertFalse(again.can_undo())

    def test_different_split_and_undo(self):
        session = self.session("Skyward Bazaar\nCafe", "Skyward Bazar\nCafe (Remastered) - Someone")
        [pair] = session.candidates()
        session.different(pair["a"], pair["b"])
        self.assertEqual(session.candidates(), [])
        cafe = next(i for i in session.items().values() if i["title"].startswith("Cafe"))
        session.split(cafe["aliases"][1])
        self.assertEqual(len(session.items()), 4)
        self.assertEqual(len(self.session("Skyward Bazaar\nCafe", "Skyward Bazar\nCafe (Remastered) - Someone").items()), 4)
        self.assertTrue(session.undo())
        self.assertTrue(session.undo())
        self.assertEqual(len(session.items()), 3)
        self.assertEqual(len(session.candidates()), 1)

    def test_bulk_merge(self):
        session = self.session("Starfish\nSun Dial", "Star Fish\nSundial")
        self.assertEqual(session.merge_confident(), 2)
        self.assertEqual(len(session.items()), 2)

    def test_same_list_twice_is_not_counted_twice(self):
        session = self.session("A\nB")
        self.assertIsNone(session.add(parse_input("A\nB", "list0")[0]))
        self.assertEqual(session.add(parse_input("C", "list0")[0]), "list0 (2)")


if __name__ == "__main__":
    unittest.main()
