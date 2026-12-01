import io
import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import __init__ as harp
from dashboard import plugin_api


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class AnthropicUsageUnitsTests(unittest.TestCase):
    def test_one_percent_used_stays_one_percent_for_tracker_and_balance(self):
        usage = harp._sibling("anthropic_usage")
        payload = {"five_hour": {"utilization": 1.0, "resets_at": "2026-12-01T09:10:00Z"},
                   "seven_day": {"utilization": 0.0, "resets_at": "2026-12-07T23:00:00Z"}}
        with patch.object(usage, "_open", return_value=Response(json.dumps(payload).encode())):
            snapshot = usage.read_anthropic("fake-token")
        reading = plugin_api._reading(snapshot)
        self.assertEqual([window["used_percent"] for window in reading["windows"]], [1.0, 0.0])
        self.assertEqual(100 - reading["windows"][0]["used_percent"], 99.0)
        self.assertEqual(reading["peak"], 1.0)
        actions = harp._sibling("pool_actions")
        row = actions.Row("max", "Max", 0, "exhausted", (reading["peak"], None), True)
        plan = actions.plan_balance([row])
        self.assertEqual(plan["bench"], [])
        self.assertEqual(plan["release"], ["max"])
        self.assertEqual(snapshot.windows[0].reset_at.isoformat(), "2026-12-01T09:10:00+00:00")

    def test_boundaries_missing_values_and_model_scopes(self):
        usage = harp._sibling("anthropic_usage")
        for value in (0, 0.1, 1, 1.5, 99, 100):
            payload = {"five_hour": {"utilization": value, "resets_at": None},
                       "seven_day": {"utilization": 0, "resets_at": None},
                       "seven_day_opus": {"utilization": 100, "resets_at": None}}
            with self.subTest(value=value), patch.object(usage, "_open", return_value=Response(json.dumps(payload).encode())):
                snapshot = usage.read_anthropic("fake")
                self.assertEqual(snapshot.windows[0].used_percent, value)
                self.assertEqual(snapshot.windows[2].scope, "model")
                self.assertEqual(plugin_api._reading(snapshot)["peak"], value)
        for value in (None, "1", True, -1, 101):
            with self.subTest(value=value), patch.object(usage, "_open", return_value=Response(json.dumps({"five_hour": {"utilization": value}}).encode())):
                self.assertIsNone(plugin_api._reading(usage.read_anthropic("fake"))["peak"])

    def test_ui_and_timer_use_the_same_per_account_reader(self):
        usage = harp._sibling("anthropic_usage")
        entry = SimpleNamespace(runtime_api_key="sk-ant-oat-fake", runtime_base_url="")
        with patch.object(usage, "read_anthropic", return_value="same snapshot") as read:
            self.assertEqual(harp.read_usage("anthropic", entry), "same snapshot")
            self.assertEqual(plugin_api._read_usage("anthropic", entry), "same snapshot")
            self.assertEqual(read.call_count, 2)

    def test_missing_account_token_never_uses_ambient_credentials(self):
        usage = harp._sibling("anthropic_usage")
        entry = SimpleNamespace(runtime_api_key="", runtime_base_url="")
        with patch('agent.account_usage.fetch_account_usage', side_effect=AssertionError('ambient credential used')):
            self.assertIsNone(usage.read_usage('anthropic', entry))

    def test_missing_week_or_malformed_reset_is_never_safe_to_balance_or_wake(self):
        usage = harp._sibling("anthropic_usage")
        actions = harp._sibling("pool_actions")
        for payload in (
            {"five_hour": {"utilization": 1, "resets_at": None}},
            {"five_hour": {"utilization": 1, "resets_at": "bad"}, "seven_day": {"utilization": 0, "resets_at": None}},
            {"five_hour": {"utilization": 1}, "seven_day": {"utilization": 0, "resets_at": None}},
        ):
            with self.subTest(payload=payload), patch.object(usage, "_open", return_value=Response(json.dumps(payload).encode())):
                snapshot = usage.read_anthropic('fake')
                self.assertIsNone(actions.account_peak(snapshot))
                self.assertFalse(actions.wake_ready(snapshot))

    def test_redirect_is_rejected_before_credentials_can_be_forwarded(self):
        usage = harp._sibling("anthropic_usage")
        handler = usage.NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 302, '', {}, 'https://other.example/'))

    def test_all_hermes_oauth_token_families_use_fixed_reader(self):
        usage = harp._sibling("anthropic_usage")
        for token in ('sk-ant-oat-fake', 'sk-ant-new-fake', 'eyJfake', 'cc-fake'):
            entry = SimpleNamespace(runtime_api_key=token, runtime_base_url='')
            with self.subTest(token=token), patch.object(usage, 'read_anthropic', return_value='correct'):
                self.assertEqual(usage.read_usage('anthropic', entry), 'correct')

    def test_truncated_response_and_huge_value_do_not_escape(self):
        import http.client
        usage = harp._sibling("anthropic_usage")
        with patch.object(usage, '_open', side_effect=http.client.IncompleteRead(b'')):
            self.assertIsNone(usage.read_anthropic('fake'))
        payload = {"five_hour": {"utilization": 10**500, "resets_at": None},
                   "seven_day": {"utilization": 0, "resets_at": None}}
        with patch.object(usage, '_open', return_value=Response(json.dumps(payload).encode())):
            self.assertIsNone(usage.read_anthropic('fake'))

    def test_bad_optional_model_window_does_not_discard_good_account_windows(self):
        usage = harp._sibling("anthropic_usage")
        payload = {"five_hour": {"utilization": 1, "resets_at": None},
                   "seven_day": {"utilization": 0, "resets_at": None},
                   "seven_day_opus": {"utilization": 100, "resets_at": "bad"}}
        with patch.object(usage, '_open', return_value=Response(json.dumps(payload).encode())):
            snapshot = usage.read_anthropic('fake')
            self.assertEqual([w.used_percent for w in snapshot.windows], [1, 0])

        for invalid_value in (10**500, "not-a-number"):
            payload["seven_day_opus"]["utilization"] = invalid_value
            payload["seven_day_opus"]["resets_at"] = None
            with self.subTest(invalid_value=invalid_value), patch.object(usage, '_open', return_value=Response(json.dumps(payload).encode())):
                self.assertEqual([w.used_percent for w in usage.read_anthropic('fake').windows], [1, 0])

    def test_failed_read_is_not_interpreted_as_full_or_empty(self):
        usage = harp._sibling("anthropic_usage")
        with patch.object(usage, "_open", side_effect=OSError("offline")):
            self.assertIsNone(usage.read_anthropic("fake"))


if __name__ == "__main__":
    unittest.main()
