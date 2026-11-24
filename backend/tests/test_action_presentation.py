import copy
import unittest

from backend.errors import ConfigError
from backend.view_schema import feature_settings


class ActionPresentation(unittest.TestCase):
    def feature(self):
        return {"selection_key": "id", "actions": [{"operation": "example.read", "row": {"id": "id"}, "output": "$", "presentation": {"placement": "row", "viewer": "structured"}}]}

    def test_valid_placements_and_stable_row_keys(self):
        for placement in ("row", "page", "dialog"):
            feature = self.feature()
            feature["actions"][0]["presentation"]["placement"] = placement
            feature_settings(feature, "example")
        feature = self.feature()
        feature.pop("selection_key")
        feature["details"] = {"row_id": "id"}
        feature_settings(feature, "example")

    def test_invalid_or_unanchored_results_are_rejected(self):
        cases = []
        for setting in ({"placement": "modal"}, {"viewer": "html"}, {"extra": True}):
            feature = self.feature()
            feature["actions"][0]["presentation"] = setting
            cases.append(feature)
        feature = self.feature()
        feature.pop("selection_key")
        cases.append(feature)
        for setting in ({"detail": True}, {"back": True}, {"result": "replace"}, {"bulk": True}):
            feature = self.feature()
            feature["actions"][0].update(setting)
            cases.append(feature)
        for field in ("output", "row"):
            feature = self.feature()
            feature["actions"][0].pop(field)
            cases.append(feature)
        for feature in cases:
            with self.subTest(feature=copy.deepcopy(feature)), self.assertRaises(ConfigError):
                feature_settings(feature, "example")
