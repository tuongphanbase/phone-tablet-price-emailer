#!/usr/bin/env python3
"""Phone & tablet prices from many Vietnamese shops -> one email.

    python phone_tablet_price_emailer.py check     # fetch every shop and show what was found
    python phone_tablet_price_emailer.py generate  # fetch, update history, write email/ and docs/
    python phone_tablet_price_emailer.py send      # send email/ with Gmail

Shops are listed in shops.json and the models you care about in
watchlist.json; neither needs a code change to edit. See README.md.

Environment variables (all optional except the Gmail ones for "send"):
    GMAIL_ADDRESS, GMAIL_APP_PASSWORD   Gmail account and app password
    PHONE_RECIPIENT                     who gets the email (default: GMAIL_ADDRESS)
    SHOPS                               only these shop ids, e.g. "tgdd,cellphones"
    FETCH_WORKERS                       pages fetched at the same time (default 8)
    SEND_ONLY_ON_CHANGE                 "true": no email when no price changed
    MIN_HOURS_BETWEEN_EMAILS            an email with no new drop or target waits this
                                        long after the last one (default 6, 0 = off)
    FORCE_SEND                          "true": email even when nothing is new
    MIN_DROP_PCT                        smallest drop listed in the email (default 3)
    ALERT_ONLY                          "true": email only for an alert (a watched model at or
                                        under its target, or a drop of ALERT_DROP_PCT or more);
                                        the daily prices go in emailer-dashboard's morning
                                        summary (since 30/12/2026, set in the workflow)
    ALERT_DROP_PCT                      smallest drop that is an alert (default 10)
    TIMEZONE                            default Asia/Ho_Chi_Minh
"""
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from phone_prices import collect, history, report, sent

import botkit

EMAIL_DIR = "email"
HISTORY_FILE = os.environ.get("PRICE_HISTORY_FILE", "state/price_history.json")
HASH_FILE = os.environ.get("STATE_FILE", "state/last_hash.txt")
SENT_FILE = os.environ.get("SENT_FILE", "state/last_email.json")


def env_flag(name):
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


def min_hours():
    try:
        return float(os.environ.get("MIN_HOURS_BETWEEN_EMAILS") or "6")
    except ValueError:
        return 6.0


def alert_drop_pct():
    try:
        return float(os.environ.get("ALERT_DROP_PCT") or "10")
    except ValueError:
        return 10.0


def now_local():
    return datetime.now(ZoneInfo(os.environ.get("TIMEZONE", "Asia/Ho_Chi_Minh")))


def dashboard_url():
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" not in repo:
        return None
    owner, name = repo.split("/", 1)
    return f"https://{owner}.github.io/{name}/"


def report_status(level, message):
    """
    Leave a note for the emailer dashboard: a GitHub Actions annotation
    titled "bot-status". Use "error" when no price came back and no email
    was sent, "warning" when some shops came back empty.
    """
    text = " ".join(str(message).split()).replace("%", "%25")
    print(f"::{level} title=bot-status::{text}", flush=True)


def run_collect():
    shops = collect.load_shops(os.environ.get("SHOPS_FILE", "shops.json"), os.environ.get("SHOPS"))
    snap = collect.collect(shops, workers=int(os.environ.get("FETCH_WORKERS") or "8"))
    return snap, collect.group_by_model(snap["items"])


def cmd_check():
    snap, groups = run_collect()
    for h in snap["shops"]:
        print(f"{h['status']:8} {h['name']:22} {h['count']:4} items  {'; '.join(h['errors'])}")
        for it in [i for i in snap["items"] if i["shop"] == h["id"]][:3]:
            print(f"           {report.vnd(it['price']):>14}  {it['name']}")
    print(f"\n{len(snap['items'])} items, {len(groups)} models, "
          f"{sum(1 for g in groups.values() if len(g['offers']) > 1)} found in more than one shop")


def cmd_generate():
    snap, groups = run_collect()
    shutil.rmtree(EMAIL_DIR, ignore_errors=True)
    if not snap["items"]:
        print("No prices found in any shop; nothing to send.")
        print(json.dumps(snap["shops"], ensure_ascii=False, indent=1))
        report_status("error", f"Không lấy được giá ở cửa hàng nào ({len(snap['shops'])} cửa hàng), không gửi email.")
        return
    empty_shops = [h["name"] for h in snap["shops"] if not h["count"]]
    if empty_shops:
        report_status("warning", f"{len(empty_shops)}/{len(snap['shops'])} cửa hàng không lấy được giá: {', '.join(empty_shops)}.")
    now = now_local()
    today = now.date().isoformat()
    hist = history.load(HISTORY_FILE)
    changes = history.update(hist, snap, groups, today)
    history.save(hist, HISTORY_FILE)

    ctx = {
        "snapshot": snap, "groups": groups, "changes": changes, "history": hist, "today": today,
        "watchlist": report.load_watchlist(os.environ.get("WATCHLIST_FILE", "watchlist.json")),
        "now_label": now.strftime("%H:%M %d/%m/%Y"), "date_label": now.strftime("%d/%m/%Y"),
        "dashboard_url": dashboard_url(),
    }
    report.write_dashboard(ctx)
    report.save_page_chart(ctx, os.path.join("docs", "chart.json"))

    fingerprint = hashlib.sha256(json.dumps(sorted((i["shop"], i.get("url") or i["name"], i["price"])
                                                   for i in snap["items"])).encode()).hexdigest()
    try:
        with open(HASH_FILE, encoding="utf-8") as f:
            unchanged = f.read().strip() == fingerprint
    except OSError:
        unchanged = False
    force = env_flag("FORCE_SEND")
    if unchanged and env_flag("SEND_ONLY_ON_CHANGE") and not force:
        print("No price changed since the last email; not sending.")
        return
    news = report.news_keys(ctx)
    last = sent.load(SENT_FILE)
    utc_now = datetime.now(timezone.utc)
    ok, why = sent.decide(last, news, utc_now, min_hours())
    if ok and env_flag("ALERT_ONLY"):
        fresh = sent.new_alerts(last, news, alert_drop_pct())
        ok, why = bool(fresh), (f"{len(fresh)} new alert(s)" if fresh else
                                "no target price reached and no big drop (the prices are in the morning summary)")
    if not ok and not force:
        print(f"Not sending: {why}.")
        return
    print(f"Sending: {'FORCE_SEND is on' if force and not ok else why}.")
    os.makedirs(os.path.dirname(HASH_FILE) or ".", exist_ok=True)
    with open(HASH_FILE, "w", encoding="utf-8") as f:
        f.write(fingerprint)
    sent.save(sent.record(last, news, utc_now, today), SENT_FILE)

    ctx["chart"] = report.history_chart(ctx)
    subject, body_html, body_text = report.build_email(ctx)
    os.makedirs(EMAIL_DIR)
    if ctx["chart"]["png"]:
        with open(os.path.join(EMAIL_DIR, "chart.png"), "wb") as f:
            f.write(ctx["chart"]["png"])
    for name, content in (("subject.txt", subject), ("body.html", body_html), ("body.txt", body_text)):
        with open(os.path.join(EMAIL_DIR, name), "w", encoding="utf-8") as f:
            f.write(content)
    print(f"Email written: {subject} ({len(snap['items'])} items, {len(changes)} price changes)")


def cmd_send():
    if not os.path.exists(os.path.join(EMAIL_DIR, "subject.txt")):
        print("No email to send.")
        return
    sender = os.environ.get("GMAIL_ADDRESS")
    password = os.environ.get("GMAIL_APP_PASSWORD")
    if not sender or not password:
        sys.exit("GMAIL_ADDRESS and GMAIL_APP_PASSWORD must be set to send.")
    recipient = os.environ.get("PHONE_RECIPIENT") or sender
    draft = botkit.read_draft(EMAIL_DIR, meta=None)
    images = []
    chart_path = os.path.join(EMAIL_DIR, "chart.png")  # EMAIL_DIR is emptied by every generate
    if os.path.exists(chart_path):
        with open(chart_path, "rb") as f:
            images.append(("pricechart", f.read(), "bieu-do.png"))
    msg = botkit.build_email(draft["subject"], sender, recipient, draft["text"], draft["html"],
                             charset="utf-8", inline_images=images)
    botkit.send_email(msg, sender, password, botkit.split_recipients(recipient))
    print(f"Sent to {recipient}")


def main():
    commands = {"check": cmd_check, "generate": cmd_generate, "send": cmd_send}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(f"usage: {sys.argv[0]} {'|'.join(commands)}")
    commands[sys.argv[1]]()


if __name__ == "__main__":
    main()
