"""Presentation is declarative and never changes operation authority or raw data."""

import unittest

from backend.errors import ConfigError
from backend.presentation_schema import value_format
from backend.tests import test_custom_pages
from backend.view_schema import define_fields, table_settings


class Presentation(unittest.TestCase):
    def test_formats_validate_for_columns_and_metrics(self):
        for value in (
            "bytes",
            "number",
            "duration",
            "latency",
            "compact",
            "percent",
            {"type": "bytes", "precision": 0},
        ):
            value_format(value, "fixture")
            define_fields(
                [{"label": "Size", "value": "size", "format": value}], "fixture"
            )
        for value in (
            "unknown",
            {},
            True,
            {"type": "bytes", "precision": True},
            {"type": "bytes", "precision": 7},
            {"type": "bytes", "unit": "MB"},
        ):
            with self.subTest(value=value), self.assertRaises(ConfigError):
                value_format(value, "fixture")
        fixture = test_custom_pages.CustomPages()
        config = fixture.config()
        page = config["pages"]["operations"]
        page["blocks"][0].update(
            format={"type": "compact", "precision": 2}, tone="info"
        )
        page["blocks"][1]["row_tone"] = 'health = "bad" ? "destructive" : "default"'
        normalized = fixture.load(config).public()["pages"][0]["blocks"]
        self.assertEqual(normalized[0]["format"]["precision"], 2)
        self.assertIn("row_tone", normalized[1])
        with self.assertRaises(ConfigError):
            table_settings({"row_tone": False}, "fixture")
