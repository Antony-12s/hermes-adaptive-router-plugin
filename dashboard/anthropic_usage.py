"""Anthropic OAuth usage, whose utilization fields are percentages, not fractions.

Hermes 0.23.5 scales values <= 1 by 100. Read the original per-credential response
instead, so both the tracker and HARP balance use the same unambiguous units.
"""

import json
import http.client
import math
import urllib.request
from datetime import datetime, timezone

URL = "https://api.anthropic.com/api/oauth/usage"
WINDOWS = (("five_hour", "Current session", "account"), ("seven_day", "Current week", "account"),
           ("seven_day_opus", "Opus week", "model"), ("seven_day_sonnet", "Sonnet week", "model"))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open(request):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=15)


def read_anthropic(token):
    from agent.account_usage import AccountUsageSnapshot, AccountUsageWindow

    request = urllib.request.Request(URL, headers={"Authorization": f"Bearer {token}",
        "anthropic-beta": "oauth-2025-04-20", "Accept": "application/json", "User-Agent": "claude-code/2.1.0"})
    try:
        with _open(request) as response:
            payload = json.load(response)
        windows = []
        for key, label, scope in WINDOWS:
            item = payload.get(key)
            if not isinstance(item, dict):
                if scope == "account":
                    return None
                continue
            used = item.get("utilization")
            if type(used) not in (int, float) or not 0 <= used <= 100 or not math.isfinite(used) or "resets_at" not in item:
                if scope == "account":
                    return None
                continue
            reset = item["resets_at"]
            try:
                if reset is not None:
                    if not isinstance(reset, str):
                        raise ValueError("invalid reset")
                    reset = datetime.fromisoformat(reset.replace("Z", "+00:00"))
                    if reset.tzinfo is None:
                        reset = reset.replace(tzinfo=timezone.utc)
            except ValueError:
                if scope == "account":
                    return None
                continue
            windows.append(AccountUsageWindow(label=label, used_percent=float(used), reset_at=reset, scope=scope))
        return AccountUsageSnapshot(provider="anthropic", source="oauth_usage_api", fetched_at=datetime.now(timezone.utc),
                                    windows=tuple(windows))
    except (ValueError, TypeError, OSError, AttributeError, OverflowError, http.client.HTTPException):
        return None


def read_usage(provider, entry):
    if provider == "anthropic":
        token = str(entry.runtime_api_key or "").strip()
        if not token:
            return None
        from agent.anthropic_credentials import _is_oauth_token
        if _is_oauth_token(token):
            return read_anthropic(token)
    from agent.account_usage import fetch_account_usage
    from agent.account_usage_cache import _identity_id_for
    return fetch_account_usage(provider, base_url=entry.runtime_base_url, api_key=entry.runtime_api_key,
                               read_only=True, identity_id=_identity_id_for(provider, entry))
