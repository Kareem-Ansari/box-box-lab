"""The pages belong to one site: the same menu everywhere, and no link that leads nowhere."""

import re
import unittest
from pathlib import Path

SITE = Path(__file__).parents[1] / "site"
PAGES = sorted(SITE.glob("*.html"))
BASE = "/box-box-lab/"  # where GitHub Pages serves the site; only 404.html needs it spelt out


class Pages(unittest.TestCase):
    def test_every_page_has_the_same_menu(self):
        menus = {}
        for page in PAGES:
            menu = re.search(r"<nav.*?</nav>", page.read_text(encoding="utf-8"), re.S)
            if page.name != "404.html":
                menus[page.name] = menu.group(0).replace(' aria-current="page"', "")
        self.assertEqual(len(set(menus.values())), 1, menus)

    def test_local_links_lead_somewhere(self):
        for page in PAGES:
            text = page.read_text(encoding="utf-8")
            for link in re.findall(r' (?:href|src)="([^"]+)"', text):
                if link.startswith(("https://", "#")):
                    continue
                target = link.removeprefix(BASE).split("#")[0]
                with self.subTest(page=page.name, link=link):
                    self.assertTrue((SITE / target).exists())

    def test_share_previews_point_at_the_page_itself(self):
        for page in PAGES:
            if page.name == "404.html":
                continue
            text = page.read_text(encoding="utf-8")
            address = "" if page.name == "index.html" else page.name
            with self.subTest(page=page.name):
                self.assertIn(f'github.io/box-box-lab/{address}" />', text)
                self.assertIn('property="og:image"', text)


if __name__ == "__main__":
    unittest.main()
