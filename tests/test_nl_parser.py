import unittest

from nl_parser import parse_nl_date_range, parse_nl_filters


class TestNLParser(unittest.TestCase):
    def test_last_7_days_returns_range(self):
        start, end = parse_nl_date_range("last 7 days")
        self.assertLessEqual(start, end)

    def test_quarter_phrase(self):
        start, end = parse_nl_date_range("Q1 2024")
        self.assertEqual(start, "2024-01-01")
        self.assertEqual(end, "2024-03-31")

    def test_filters_with_status(self):
        filters = parse_nl_filters("status:submitted")
        self.assertTrue(any(f[0] == "status" for f in filters))


if __name__ == "__main__":
    unittest.main()
