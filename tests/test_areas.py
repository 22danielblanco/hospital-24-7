from html.parser import HTMLParser
from pathlib import Path
import unittest


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class AreaNavigation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = Markup()
        cls.front = Path(__file__).resolve().parents[1] / "frontend"
        doc.feed((cls.front / "index.html").read_text(encoding="utf-8"))
        cls.tags = doc.tags
        cls.ids = [a["id"] for _, a in doc.tags if "id" in a]

    def test_sidebar_and_subnavigation(self):
        main = {a["data-view"] for _, a in self.tags if "nav-item" in a.get("class", "").split()}
        self.assertEqual(main, {"hospital", "agents", "office", "tasks", "operations", "pharmacy",
                                "incidents", "command", "hl7"})
        views = {a["id"][5:] for t, a in self.tags if t == "section" and a.get("id","").startswith("view-")}
        self.assertEqual(views-main, {"activity", "fhir", "mapping", "scenarios"})
        for _, attrs in self.tags:
            for target in ("data-view", "data-goto"):
                if target in attrs:
                    self.assertIn(attrs[target], views)

    def test_all_panes_and_filters_have_unique_targets(self):
        self.assertEqual(len(self.ids), len(set(self.ids)))
        controls = [a["aria-controls"] for _, a in self.tags if "data-pane" in a]
        self.assertEqual(sorted(controls), sorted(a["id"] for _, a in self.tags if a.get("class")=="area-pane"))
        for _, a in self.tags:
            if "data-find" in a:
                self.assertIn(a["data-find"], self.ids)
                self.assertTrue(a.get("aria-label"))

    def test_static_assets(self):
        for _, attrs in self.tags:
            for key in ("src", "href"):
                value = attrs.get(key, "")
                if value.startswith("/static/"):
                    self.assertTrue((self.front / value[8:]).is_file(), value)
