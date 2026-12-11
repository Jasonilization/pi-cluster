"""Validation boundaries for hosted natural-language work plans."""

from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from atlas.work import make_work_plan, validate_generated_script


class WorkPlanTest(unittest.TestCase):
    def enabled(self, payload: dict):
        return mock.patch.dict(os.environ, {"ATLAS_AI_ENABLED": "1"}), mock.patch(
            "atlas.work.hosted_summary", return_value=json.dumps(payload)
        )

    def test_valid_plan_is_bounded_and_returned(self):
        payload = {
            "summary": "Compute a small sequence.",
            "steps": [{
                "name": "sequence", "script": "import math\nprint(math.sqrt(16))\nresult = 'done'\n",
                "memory_mb": 128, "timeout_seconds": 10,
            }],
        }
        enabled, hosted = self.enabled(payload)
        with enabled, hosted:
            plan = make_work_plan("calculate a sequence")
        self.assertEqual(plan["summary"], payload["summary"])
        self.assertEqual(plan["steps"][0]["memory_mb"], 128)

    def test_disallowed_import_is_refused(self):
        payload = {
            "summary": "Invalid system access.",
            "steps": [{"name": "bad", "script": "import os\nprint(os.environ)\n", "memory_mb": 128, "timeout_seconds": 10}],
        }
        enabled, hosted = self.enabled(payload)
        with enabled, hosted:
            with self.assertRaises(RuntimeError):
                make_work_plan("read secrets")

    def test_dunder_escape_is_refused(self):
        with self.assertRaises(ValueError):
            validate_generated_script("print(__builtins__)\n")
        with self.assertRaises(ValueError):
            validate_generated_script("print(getattr(math, 'sqrt'))\n")

    def test_malformed_provider_response_is_refused(self):
        enabled, hosted = self.enabled({"summary": "missing steps"})
        with enabled, hosted:
            with self.assertRaises(RuntimeError):
                make_work_plan("calculate")


if __name__ == "__main__":
    unittest.main()
