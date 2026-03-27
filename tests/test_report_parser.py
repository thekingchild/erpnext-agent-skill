import unittest

from report_parser import normalize_report


class TestReportParser(unittest.TestCase):
    def test_normalize_columns_result_shape(self):
        raw = {
            "message": {
                "columns": ["Customer", "Amount:Currency"],
                "result": [["CUST-0001", 1200]],
            }
        }
        out = normalize_report(raw)
        self.assertEqual(len(out["columns"]), 2)
        self.assertEqual(len(out["rows"]), 1)

    def test_normalize_list_of_dicts(self):
        raw = [{"name": "SO-0001", "status": "Draft"}]
        out = normalize_report(raw)
        self.assertEqual(len(out["rows"]), 1)
        self.assertIn("name", out["rows"][0])


if __name__ == "__main__":
    unittest.main()
