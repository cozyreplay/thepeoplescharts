"""Run with: python -m unittest discover tests"""

import io
import json
import re
import tempfile
import unittest

from peoples_charts import create_app, db as database, dedupe, matching, ranking, store
from peoples_charts.textparse import parse_input, parse_lines, to_lines


class Parsing(unittest.TestCase):
    def titles(self, text):
        return [i["title"] for i in parse_lines(text)]

    def test_numbering(self):
        self.assertEqual(self.titles("1. Chess\n2) Go\n#3 Uno\n- Risk"), ["Chess", "Go", "Uno", "Risk"])
        self.assertEqual(self.titles("1 Chess\n2 Go"), ["Chess", "Go"])
        self.assertEqual(self.titles("7 Lanterns\n1850\n3000: A Tide Story"),
                         ["7 Lanterns", "1850", "3000: A Tide Story"])

    def test_round_trip(self):
        items = parse_lines("Night Ferry - Harbor Remix\tPaper Foxes\nOrchard - Revisited\t\n1850 - Ada Vale")
        self.assertEqual(parse_lines(to_lines(items)), items)
        self.assertEqual(items[0]["title"], "Night Ferry - Harbor Remix")

    def test_csv_and_comma_titles(self):
        [parsed] = parse_input('rank,title,artist\n2,"Rain, Then Sun",B\n1,Kite,B', "mine")
        self.assertEqual([i["title"] for i in parsed["entries"]], ["Kite", "Rain, Then Sun"])
        self.assertEqual([i["title"] for i in parse_input("Salt, Inc.\nUp")[0]["entries"]], ["Salt, Inc.", "Up"])

    def test_original_json_format(self):
        rows = [{"platform": "a", "week": "W1", "rank": 1, "title": "X", "artist": "Y", "isrc": "UNKNOWN"},
                {"platform": "a", "week": "W2", "rank": 1, "album": "Z", "artist": "Y", "isrc": "us-abc-12-34567"}]
        parsed = parse_input(json.dumps(rows))
        self.assertEqual([(p["edition"], p["name"]) for p in parsed], [("W1", "a"), ("W2", "a")])
        self.assertEqual([p["entries"][0]["code"] for p in parsed], ["", "USABC1234567"])


class Database(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        path = f"{self.folder.name}/test.db"
        database.init(path)
        self.db = database.connect(path)
        self.chart = store.create_chart(self.db, "t")

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def add(self, name, text, edition=0):
        editions = ranking.editions_of(self.db, self.chart)
        while len(editions) <= edition:
            store.add_edition(self.db, self.chart)
            editions = ranking.editions_of(self.db, self.chart)
        return store.write_list(self.db, self.chart, editions[edition]["id"], name, parse_input(text)[0]["entries"])

    def titles(self):
        return sorted(i["title"] for i in dedupe.catalog(self.db, self.chart).values())

    def info(self):
        return self.db.execute("SELECT * FROM charts WHERE id = ?", (self.chart,)).fetchone()

    def rows(self, edition=-1):
        return ranking.timeline(self.db, self.info())[edition]["rows"]


class Dedupe(Database):
    def test_automatic_matching(self):
        self.add("a", "Tide And A Drum - Ada Vale, June Park\nMoss & Lantern\nCafé\nUp (Remastered)")
        stats = self.add("b", "Tide and a Drum (feat. June Park) - Ada Vale\nMoss and Lantern\nCafe\nUp")
        self.assertEqual((stats["new"], stats["matched"] + stats["known"]), (0, 4))
        self.assertEqual(len(self.titles()), 4)

    def test_credit_separators_do_not_matter(self):
        self.add("a", "Linger - The Young Marlow & Ada Vale")
        self.add("b", "Linger - The Young Marlow, Ada Vale")
        self.add("c", "Linger (w/ Ada Vale) - The Young Marlow")
        self.assertEqual(len(self.titles()), 1)

    def test_different_things_stay_apart(self):
        self.add("a", "Lantern - Ada Vale\nRobot Garden 2\n+\n÷")
        self.add("b", "Lantern - Marlow Reed\nRobot Garden 3")
        self.assertEqual(len(self.titles()), 6)
        self.assertEqual([c["reason"] for c in dedupe.candidates(self.db, self.chart)], ["Same title, different creator"])

    def test_names_are_not_truncated(self):
        self.assertEqual(matching.normalize_creator("Marlow, The Maker"), "marlow the maker")
        self.assertEqual(matching.normalize_creator("Juniper and the Engine"), "juniper the engine")

    def test_same_code_is_same_item(self):
        rows = [{"title": "Song", "isrc": "AA1112200001"}, {"title": "Totally Other Name", "isrc": "AA1112200001", "list": "b"}]
        for group in parse_input(json.dumps(rows)):
            store.write_list(self.db, self.chart, ranking.editions_of(self.db, self.chart)[0]["id"],
                             group["name"], group["entries"])
        self.assertEqual(len(self.titles()), 1)

    def test_merge_is_remembered_and_can_be_undone(self):
        self.add("a", "Skyward Bazaar")
        self.add("b", "Skyward Bazar")
        [pair] = dedupe.candidates(self.db, self.chart)
        self.assertGreaterEqual(pair["confidence"], 85)
        dedupe.merge(self.db, self.chart, pair["a"]["id"], [pair["b"]["id"]])
        self.assertEqual(len(self.titles()), 1)
        self.assertEqual(self.add("c", "Skyward Bazar")["known"], 1)
        self.assertEqual(len(self.titles()), 1)
        log = self.db.execute("SELECT id FROM merge_log").fetchone()["id"]
        self.assertTrue(dedupe.undo(self.db, self.chart, log))
        self.assertEqual(len(self.titles()), 2)

    def test_merge_keeps_the_chosen_name(self):
        self.add("a", "Skyward Bazaar")
        self.add("b", "Skyward Bazaar")
        self.add("c", "Skyward Bazar")
        ids = {i["title"]: i["id"] for i in dedupe.catalog(self.db, self.chart).values()}
        dedupe.merge(self.db, self.chart, ids["Skyward Bazar"], [ids["Skyward Bazaar"]])
        self.assertEqual(self.titles(), ["Skyward Bazar"])
        dedupe.undo(self.db, self.chart, self.db.execute("SELECT id FROM merge_log").fetchone()["id"])
        self.assertEqual(self.titles(), ["Skyward Bazaar", "Skyward Bazar"])

    def test_different_is_never_asked_again(self):
        self.add("a", "Skyward Bazaar")
        self.add("b", "Skyward Bazar")
        [pair] = dedupe.candidates(self.db, self.chart)
        dedupe.keep_apart(self.db, self.chart, pair["a"]["id"], pair["b"]["id"])
        self.assertEqual(dedupe.candidates(self.db, self.chart), [])

    def test_split(self):
        self.add("a", "Cafe")
        self.add("b", "The Cafe (Remastered) - Someone")
        [item] = dedupe.catalog(self.db, self.chart).values()
        self.assertIsNotNone(dedupe.split(self.db, self.chart, item["aliases"][1]["id"]))
        self.assertEqual(len(self.titles()), 2)
        self.assertEqual(dedupe.candidates(self.db, self.chart), [])

    def test_other_candidate_reasons(self):
        self.add("a", "Starfish\nDrift - Ada Vale\nNight Ferry")
        self.add("b", "Star Fish\nAda Vale - Drift\nNight Ferry (Remix)")
        reasons = {c["reason"] for c in dedupe.candidates(self.db, self.chart)}
        self.assertEqual(reasons, {"Only spacing differs", "Title and creator are swapped", "May be a different version"})


class Ranking(Database):
    def test_scoring(self):
        self.add("a", "A\nB\nC")
        self.add("b", "C\nB\nD")
        self.add("c", "E\nB\nC")
        self.assertEqual(self.rows()[0]["title"], "C")
        store.update_settings(self.db, self.chart, "t", "points", 100, "none")
        self.assertEqual([r["title"] for r in self.rows()][:2], ["B", "C"])

    def test_one_list_counts_once(self):
        self.add("a", "X\nX (Remastered)")
        self.assertEqual([(r["title"], r["score"]) for r in self.rows()], [("X", 1.0)])

    def test_history(self):
        self.add("a", "A\nB\nC", 0)
        self.add("a", "B\nA\nD", 1)
        store.add_edition(self.db, self.chart)  # empty edition
        self.add("a", "C\nA\nB", 3)
        steps = ranking.timeline(self.db, self.info())
        self.assertEqual([r["movement"] for r in steps[1]["rows"]], ["up", "down", "new"])
        self.assertEqual([r["title"] for r in steps[1]["dropped"]], ["C"])
        self.assertEqual(steps[2]["rows"], [])
        c, a, b = steps[3]["rows"]
        self.assertEqual((c["movement"], c["peak"], c["run"]), ("back", 1, 2))
        self.assertEqual((a["movement"], a["peak"], a["run"]), ("same", 1, 3))
        self.assertEqual((b["movement"], b["peak"], b["previous"]), ("down", 1, 1))


class Backups(Database):
    def test_round_trip_keeps_decisions(self):
        self.add("a", "Skyward Bazaar\nMoss")
        self.add("b", "Skyward Bazar\nMosss")
        pairs = {c["a"]["title"]: c for c in dedupe.candidates(self.db, self.chart)}
        dedupe.merge(self.db, self.chart, pairs["Skyward Bazaar"]["a"]["id"], [pairs["Skyward Bazaar"]["b"]["id"]])
        dedupe.keep_apart(self.db, self.chart, pairs["Moss"]["a"]["id"], pairs["Moss"]["b"]["id"])
        data = json.loads(json.dumps(store.backup(self.db, self.info())))
        self.chart = store.restore(self.db, data)
        self.assertEqual(len(self.titles()), 3)
        self.assertEqual(dedupe.candidates(self.db, self.chart), [])

    def test_browser_version_backup(self):
        data = {"name": "old", "merges": [["skyward bazaar|", "skyward bazar|"]], "apart": [],
                "editions": [{"label": "E", "lists": [
                    {"name": "a", "items": [{"title": "Skyward Bazaar", "by": ""}]},
                    {"name": "b", "items": [{"title": "Skyward Bazar", "by": ""}]}]}]}
        self.chart = store.restore(self.db, data)
        self.assertEqual(len(self.titles()), 1)

    def test_backup_without_editions_still_opens(self):
        self.chart = store.restore(self.db, {"name": "empty", "editions": []})
        self.assertEqual(len(ranking.editions_of(self.db, self.chart)), 1)

    def test_rejects_other_files(self):
        damaged = {"format": "peoples-charts/2", "editions": [{"lists": [{"items": [{"title": "A"}]}]}],
                   "items": [{"aliases": [["a", ""]], "title": {"not": "text"}}]}
        for bad in ({}, [], {"editions": [1]}, damaged):
            with self.assertRaises(ValueError):
                store.restore(self.db, bad)


class Web(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.client = create_app(self.folder.name).test_client()
        page = self.client.get("/").get_data(as_text=True)
        self.csrf = re.search(r'name="csrf" content="(\w+)"', page)[1]

    def tearDown(self):
        self.folder.cleanup()

    def post(self, url, data=None, **kwargs):
        return self.client.post(url, data={"csrf": self.csrf, **(data or {})}, follow_redirects=True, **kwargs)

    def test_protection(self):
        self.assertEqual(self.client.post("/charts", data={"name": "x"}).status_code, 400)
        self.assertEqual(self.client.get("/", headers={"Host": "evil.example"}).status_code, 403)
        self.assertEqual(self.client.get("/charts/99").status_code, 404)

    def test_theme(self):
        self.post("/charts", {"name": "x"})
        self.assertNotIn("data-theme", self.client.get("/").get_data(as_text=True))
        page = self.post("/appearance", {"theme": "light", "chart": 1}).get_data(as_text=True)
        self.assertIn('data-theme="light"', page)
        self.post("/appearance", {"theme": "nonsense"})
        self.assertIn('data-theme="light"', self.client.get("/").get_data(as_text=True))

    def test_layout(self):
        self.post("/charts", {"name": "x"})
        self.assertIn('data-layout="left"', self.client.get("/").get_data(as_text=True))
        self.post("/appearance", {"theme": "dark", "chart": 1})
        page = self.post("/appearance", {"layout": "centered", "chart": 1}).get_data(as_text=True)
        self.assertIn('data-theme="dark" data-layout="centered"', page)

    def test_element_ids_the_script_uses_are_unambiguous(self):
        self.post("/charts", {"name": "x"})
        settings = self.client.get("/charts/1/settings").get_data(as_text=True)
        self.assertNotIn('id="find-pictures"', settings)

    def test_whole_flow(self):
        self.assertEqual(self.post("/charts", {"name": "<b>Games</b>"}).status_code, 200)
        self.post("/charts/1/lists", {"edition": 1, "name": "Sam", "text": "Harbor Kings\n=SUM(A1)\nSkyward Bazaar"})
        added = self.post("/charts/1/lists", {
            "edition": 1, "name": "", "text": "",
            "files": (io.BytesIO(b"Harbor Kings\nSkyward Bazar"), "Priya.txt")})
        self.assertIn("Added 1 list with 2 entries", added.get_data(as_text=True))

        for url in ("", "/lists", "/lists?list=1", "/duplicates", "/items", "/items?q=harbor", "/items/1",
                    "/history", "/settings"):
            response = self.client.get("/charts/1" + url)
            self.assertEqual(response.status_code, 200, url)
            self.assertNotIn("<b>Games</b>", response.get_data(as_text=True))

        self.assertIn("'=SUM(A1)", self.client.get("/charts/1/export.csv").get_data(as_text=True))
        self.post("/charts/1/duplicates", {"action": "bulk"})
        self.post("/charts/1/items/merge", {"item": [1, 2]})
        self.post("/charts/1/items/1", {"action": "rename", "title": "Kings", "creator": ""})
        self.assertIn("Kings", self.client.get("/charts/1").get_data(as_text=True))

        self.assertEqual(self.client.get("/charts/1/export.txt").status_code, 200)
        self.assertEqual(self.client.get("/charts/1/export.html").status_code, 200)
        backup = self.client.get("/charts/1/export.json").data
        restored = self.post("/restore", {"backup": (io.BytesIO(backup), "b.json")})
        self.assertIn("Backup restored", restored.get_data(as_text=True))

        self.post("/charts/1/lists/1/delete")
        self.post("/charts/1/editions", {"label": "Next"})
        self.post("/charts/1/delete")
        self.assertEqual(self.client.get("/charts/1").status_code, 404)


if __name__ == "__main__":
    unittest.main()
