"""Print one coin's daily Sentiment Index from AssetFeed as JSON.

    python daily_mood.py bitcoin

The key is read from ASSETFEED_API_KEY. Standard library only.
"""

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone

ENDPOINT = "https://api.assetfeed.com/api/v2/get_chart_data"
DAYS = 7


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the Authorization header to another address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_series(body):
    reply = json.loads(body)
    if reply["success"] is not True:
        raise ValueError("success is not true")
    data = reply["data"]
    series = []
    for point in data["series"]:
        value = point["value"]
        if value is not None and not isinstance(value, (int, float)):
            raise ValueError("value is not a number")
        day = date.fromisoformat(point["date"]).isoformat()
        series.append({"date": day, "value": value})
    series.sort(key=lambda point: point["date"])
    return data["asset"]["name"], series


def daily_mood(coin, key, open_url, today):
    """Return (exit code, result). Never raises for a bad reply."""
    result = {"source": "assetfeed", "available": False, "coin": coin}
    query = urllib.parse.urlencode(
        {"class": "crypto", "identifier": coin, "kind": "index", "days": DAYS}
    )
    request = urllib.request.Request(
        ENDPOINT + "?" + query,
        headers={"Authorization": "Bearer " + key, "User-Agent": "daily-mood-skill"},
    )
    try:
        with open_url(request, timeout=15) as response:
            body = response.read()
        name, series = read_series(body)
    except urllib.error.HTTPError as error:
        result["reason"] = "AssetFeed answered HTTP %d" % error.code
        # 404 and 422 mean there is nothing for this coin, not that the run failed.
        return (0 if error.code in (404, 422) else 1), result
    except OSError:
        result["reason"] = "could not reach AssetFeed"
        return 1, result
    except (ValueError, KeyError, TypeError):
        result["reason"] = "unexpected reply from AssetFeed"
        return 1, result

    scored = [point for point in series if point["value"] is not None]
    if not scored:
        result["reason"] = "no scored day in the last %d days" % DAYS
        return 0, result

    latest = scored[-1]
    result.update(
        available=True,
        name=name,
        scale="0 = very bearish, 100 = very bullish",
        day=latest["date"],
        value=latest["value"],
        days_old=(today - date.fromisoformat(latest["date"])).days,
        series=series,
    )
    return 0, result


def main(argv, env, open_url, today, out):
    coin = argv[0].strip().lower() if len(argv) == 1 else ""
    key = env.get("ASSETFEED_API_KEY", "").strip()
    result = {"source": "assetfeed", "available": False, "coin": coin}
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", coin):
        code = 1
        result["reason"] = "pass one coin slug, for example: bitcoin"
    elif not key:
        code = 1
        result["reason"] = "ASSETFEED_API_KEY is not set"
    else:
        code, result = daily_mood(coin, key, open_url, today)
    json.dump(result, out, indent=2)
    out.write("\n")
    return code


if __name__ == "__main__":
    sys.exit(
        main(
            sys.argv[1:],
            os.environ,
            urllib.request.build_opener(NoRedirect).open,
            datetime.now(timezone.utc).date(),
            sys.stdout,
        )
    )
