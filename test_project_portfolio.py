import hashlib
import unittest
from project_portfolio import parse_rows


class PortfolioTests(unittest.TestCase):
    def test_preserves_reviewed_hint_only_for_unchanged_source(self):
        row = {"values": [{"formattedValue": x} for x in
                           ["01", "Project", "Origin", "Owner", "Testing", "", "", "85", "Note"]]}
        row["values"][6]["userEnteredValue"] = {"formulaValue": '=HYPERLINK("https://docs.google.com/document/d/abc/edit";"Passport")'}
        prior = {"projects": [{"id": "01", "name": "Project", "status": "Testing",
                              "noteHash": hashlib.sha256(b"Note").hexdigest(),
                              "action": "Review", "related": "Partner"}]}
        result = parse_rows([row], prior, "now")["projects"][0]
        self.assertEqual(result["action"], "Review")
        self.assertEqual(result["passport"], "https://docs.google.com/document/d/abc/edit")
        row["values"][8]["formattedValue"] = "Changed"
        self.assertNotEqual(parse_rows([row], prior, "now")["projects"][0]["action"], "Review")

    def test_empty_source_rejected(self):
        with self.assertRaises(ValueError):
            parse_rows([], {}, "now")


if __name__ == "__main__":
    unittest.main()
