import os
import unittest

from skill_main import handle_intent


class TestSkillMain(unittest.TestCase):
    def test_missing_credentials_returns_error(self):
        keys = [
            "ERPNEXT_SITE_URL",
            "ERPNEXT_API_KEY",
            "ERPNEXT_API_SECRET",
            "ERPNEXT_USERNAME",
            "ERPNEXT_PASSWORD",
        ]
        original = {k: os.environ.get(k) for k in keys}
        for k in keys:
            os.environ.pop(k, None)

        try:
            result = handle_intent("test_connect", {})
            self.assertIn("error", result)
        finally:
            for k, v in original.items():
                if v is not None:
                    os.environ[k] = v

    def test_missing_doctype_validation(self):
        result = handle_intent("list", {})
        self.assertIn("error", result)


if __name__ == "__main__":
    unittest.main()
