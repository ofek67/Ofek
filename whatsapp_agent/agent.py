#!/usr/bin/env python3
"""WhatsApp outreach agent for event halls.

Two modes:
  links  - builds links.html with a personal wa.me link per hall. You tap each
           link and press "send" from your own WhatsApp. No API, no ban risk.
  api    - sends through the official WhatsApp Cloud API (Meta). Needs a
           business number, an access token and an approved message template.

Every successful send is written to sent_log.csv so a hall is never messaged twice.
Numbers listed in optout.txt are always skipped.
"""
import argparse
import csv
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "sent_log.csv")
OPTOUT = os.path.join(HERE, "optout.txt")


def normalize_phone(raw, country="972"):
    """'050-123 4567' -> '972501234567'. Returns None if it doesn't look valid."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0"):
        digits = country + digits[1:]
    return digits if 10 <= len(digits) <= 15 else None


def is_landline(phone):
    """Israeli landlines: 02/03/04/08/09 -> may not have WhatsApp."""
    return phone.startswith("972") and phone[3:4] in "23489"


def load_env(path):
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def read_set(path, col=None):
    if not os.path.exists(path):
        return set()
    if col:
        with open(path, encoding="utf-8") as f:
            return {r[col] for r in csv.DictReader(f)}
    return {normalize_phone(l) for l in open(path, encoding="utf-8") if l.strip()}


def log_sent(phone, name, mode):
    new = not os.path.exists(LOG)
    with open(LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["phone", "name", "mode", "time"])
        w.writerow([phone, name, mode, datetime.now().isoformat(timespec="seconds")])


def render(template, row):
    class Safe(dict):
        def __missing__(self, k):
            return ""
    return template.format_map(Safe(row)).strip()


def send_api(phone, row):
    token = os.environ["WA_TOKEN"]
    pid = os.environ["WA_PHONE_NUMBER_ID"]
    body = {
        "messaging_product": "whatsapp",
        "to": phone,
        "type": "template",
        "template": {
            "name": os.environ.get("WA_TEMPLATE_NAME", "hall_inquiry"),
            "language": {"code": os.environ.get("WA_TEMPLATE_LANG", "he")},
            # Template variable {{1}} = hall name
            "components": [{"type": "body", "parameters": [
                {"type": "text", "text": row.get("name", "")}]}],
        },
    }
    req = urllib.request.Request(
        f"https://graph.facebook.com/v21.0/{pid}/messages",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main():
    p = argparse.ArgumentParser(description="WhatsApp outreach to event halls")
    p.add_argument("--csv", default=os.path.join(HERE, "halls.csv"))
    p.add_argument("--message", default=os.path.join(HERE, "message.txt"))
    p.add_argument("--mode", choices=["links", "api"], default="links")
    p.add_argument("--limit", type=int, default=50, help="max messages per run")
    p.add_argument("--delay", type=float, default=20, help="seconds between API sends")
    p.add_argument("--dry-run", action="store_true", help="show what would be sent")
    p.add_argument("--resend", action="store_true", help="ignore sent_log.csv")
    a = p.parse_args()

    load_env(os.path.join(HERE, ".env"))
    template = open(a.message, encoding="utf-8").read()
    sent = set() if a.resend else read_set(LOG, "phone")
    optout = read_set(OPTOUT)

    with open(a.csv, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    todo, seen = [], set()
    for row in rows:
        phone = normalize_phone(row.get("phone"))
        if not phone:
            print(f"! skip (bad phone): {row.get('name')} {row.get('phone')}")
        elif phone in optout:
            print(f"- skip (opt-out): {row.get('name')}")
        elif phone in sent or phone in seen:
            print(f"- skip (already contacted): {row.get('name')}")
        else:
            seen.add(phone)
            todo.append((phone, row))
    todo.sort(key=lambda t: int(t[1].get("priority") or 9))
    todo = todo[: a.limit]
    print(f"\n{len(todo)} hall(s) to contact (mode={a.mode})\n")

    if a.mode == "links":
        items = []
        for phone, row in todo:
            text = render(template, row)
            url = f"https://wa.me/{phone}?text={urllib.parse.quote(text)}"
            star = "⭐ " if row.get("priority") == "1" else ""
            land = (' <small style="color:#b45309">☎ קו נייח – ייתכן שאין וואטסאפ, '
                    'אם לא עובד: להתקשר ולבקש נייד</small>') if is_landline(phone) else ""
            items.append(f'<li>{star}<a href="{html.escape(url)}" target="_blank">'
                         f'{html.escape(row.get("name", phone))}</a> '
                         f'<small>{row.get("city", "")} · {phone}</small>{land}</li>')
            print(f"  {star}{row.get('name')} ({phone}){' [landline]' if land else ''}")
        out = os.path.join(HERE, "links.html")
        with open(out, "w", encoding="utf-8") as f:
            f.write('<!doctype html><meta charset="utf-8"><meta name="viewport" '
                    'content="width=device-width"><body dir="rtl" style="font:18px '
                    'sans-serif;padding:16px"><h2>הודעות לאולמות</h2><ol style="'
                    'line-height:2.4">' + "".join(items) + "</ol></body>")
        if not a.dry_run:
            for phone, row in todo:
                log_sent(phone, row.get("name", ""), "links")
        print(f"\nOpen {out} on your phone and tap each hall to send.")
        return

    missing = [k for k in ("WA_TOKEN", "WA_PHONE_NUMBER_ID") if not os.environ.get(k)]
    if missing and not a.dry_run:
        sys.exit(f"Missing {', '.join(missing)} - copy config.example.env to .env")
    for i, (phone, row) in enumerate(todo):
        if a.dry_run:
            print(f"  [dry-run] {row.get('name')} -> {phone}")
            continue
        try:
            res = send_api(phone, row)
            log_sent(phone, row.get("name", ""), "api")
            print(f"  ✓ {row.get('name')} ({res.get('messages', [{}])[0].get('id')})")
        except Exception as e:
            detail = e.read().decode() if hasattr(e, "read") else str(e)
            print(f"  ✗ {row.get('name')}: {detail}")
        if i < len(todo) - 1:
            time.sleep(a.delay)


if __name__ == "__main__":
    main()
