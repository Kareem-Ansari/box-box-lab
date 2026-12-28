"""The scores on the Models page are copied from docs/: check that the two agree."""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]


def doc_rows(path):
    """Every table row in a Markdown file, with the first header cell of its table."""
    header = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if header is None:
            header = cells[0]
        elif not line.startswith("|-"):
            yield header, cells


def documented(rows, column, row):
    """What the doc says for one cell of a table on the page, or None if it says nothing."""
    # A few rows were only scored once, so they sit in another table of the doc.
    place = {**column, **row.get("only", {})}
    key = column.get("key", []) + row["key"]
    for header, cells in rows:
        if place.get("header", header) == header and cells[: len(key)] == key:
            text = cells[place["cell"]]
            return text.split(" / ")[row["part"]] if "part" in row else text
    return None


class Scores(unittest.TestCase):
    def test_every_number_on_the_page_is_the_one_in_the_docs(self):
        tables = json.loads((ROOT / "site/model-scores.json").read_text(encoding="utf-8"))
        for name, table in tables.items():
            rows = list(doc_rows(ROOT / table["doc"]))
            for row in table["rows"]:
                for index, (column, shown) in enumerate(
                    zip(table["columns"], row["values"], strict=True)
                ):
                    # "only" rows have a score in the first column and nowhere else.
                    if "only" in row and index:
                        self.assertIsNone(shown)
                        continue
                    with self.subTest(table=name, row=row["name"], column=column["label"]):
                        self.assertEqual(shown, documented(rows, column, row))


if __name__ == "__main__":
    unittest.main()
