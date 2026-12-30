"""Remembers what the recent emails said (state/last_email.json), so a run
started soon after another one does not email the same news again.

On 21/12/2026 two runs started a minute apart both emailed: the second one
fetched 412 items instead of 477 (a shop answered with fewer products), so
the "did any price change" fingerprint differed although it had no news
the first email had not already given.

News is what the email is for: the price drops it lists and the watched
models at or under their target price. A run emails when it has news no
recent email gave, or when the last email is at least `min_hours` old
(the twice-daily schedule).
"""
import json
import os
from datetime import datetime, timedelta, timezone

KEEP_DAYS = 3


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("news"), list):
            return data
    except (OSError, ValueError):
        pass
    return None


def save(state, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def _sent_at(state):
    try:
        t = datetime.fromisoformat(state["sent_at"])
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (KeyError, TypeError, ValueError):
        return None


def decide(state, news, now, min_hours):
    """(send?, reason). `news` is a set of keys from report.news_keys."""
    last = _sent_at(state) if state else None
    if last is None:
        return True, "no email sent before"
    new = set(news) - {k for k, _ in state["news"]}
    if new:
        return True, f"{len(new)} new item(s) of news"
    age = (now - last).total_seconds() / 3600
    if age < min_hours:
        return False, (f"nothing new since the email sent {age:.1f} h ago "
                       f"(an email without news waits {min_hours:g} h)")
    return True, f"last email was {age:.1f} h ago"


def record(state, news, now, today):
    """The state after sending an email with `news` on `today`."""
    cutoff = (datetime.fromisoformat(today) - timedelta(days=KEEP_DAYS)).date().isoformat()
    kept = [[k, d] for k, d in (state or {}).get("news", []) if d >= cutoff and k not in news]
    return {"sent_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
            "news": kept + [[k, today] for k in sorted(news)]}


def alerts(news, drop_pct):
    """The news worth an email of its own since 30/12/2026, when the daily
    prices go in emailer-dashboard's morning summary: a watched model at or
    under its target, or a drop of at least `drop_pct` percent."""
    out = set()
    for key in news:
        kind = key.split("|", 1)[0]
        if kind == "target":
            out.add(key)
        elif kind == "drop":
            try:
                before, after = (float(x) for x in key.rsplit("|", 2)[1:])
            except ValueError:
                continue
            if before > 0 and (before - after) * 100 / before >= drop_pct:
                out.add(key)
    return out


def new_alerts(state, news, drop_pct):
    """The alerts in `news` that no recent email gave."""
    told = {k for k, _ in (state or {}).get("news", [])}
    return alerts(news, drop_pct) - told

