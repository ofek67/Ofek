"""Entry point.

  python -m lead_agent login          # once: log into Facebook in the opened browser
  python -m lead_agent test-whatsapp  # check that WhatsApp messages arrive
  python -m lead_agent run            # scan groups and send new leads
  python -m lead_agent run --dry-run  # scan and print, don't send
"""
import argparse
import time
from pathlib import Path

import yaml

from .classifier import Lead, classify
from .facebook import Post, login, scrape_all
from .store import SeenStore
from .whatsapp import send_whatsapp

ROOT = Path(__file__).resolve().parent.parent
PROFILE_DIR = ROOT / "fb_profile"
DB_PATH = ROOT / "seen.sqlite"


def load_config() -> dict:
    path = ROOT / "config.yaml"
    if not path.exists():
        raise SystemExit("לא נמצא config.yaml. העתק את config.example.yaml ל-config.yaml ומלא אותו.")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def format_lead(lead: Lead, post: Post) -> str:
    fire = "🔥" if lead.score >= 80 else "✨"
    return (
        f"{fire} ליד חדש: {lead.event_type} ({lead.score}/100)\n"
        f"👥 קבוצה: {post.group_name}\n"
        f"🎯 מחפשים: {lead.looking_for}\n"
        f"📅 תאריך: {lead.event_date}\n"
        f"📍 מיקום: {lead.location}\n"
        f"🧒 גילאים/משתתפים: {lead.kids_age_or_guests}\n"
        f"💰 תקציב: {lead.budget}\n"
        f"📞 יצירת קשר: {lead.contact}\n"
        f"💡 מה להציע: {lead.what_to_offer}\n\n"
        f"✍️ הודעה מוכנה (העתק ושלח):\n{lead.suggested_reply}\n\n"
        f"🔗 לפוסט: {post.url}"
    )


def run(dry_run: bool) -> None:
    cfg = load_config()
    scan = cfg.get("scan", {})
    store = SeenStore(DB_PATH)
    catalog = (ROOT / "catalog.md").read_text(encoding="utf-8")

    posts = scrape_all(PROFILE_DIR, cfg["groups"], scan.get("scrolls_per_group", 6), scan.get("headless", False))
    unique = {p.post_id: p for p in posts}
    new_posts = [p for p in unique.values() if not (scan.get("skip_seen", True) and store.is_seen(p.post_id))]
    print(f"[agent] {len(unique)} posts found, {len(new_posts)} new")
    if not new_posts:
        return

    leads = classify(new_posts, catalog, cfg.get("service_areas", []), cfg.get("claude", {}).get("model", "claude-opus-5-5"))
    by_id = {p.post_id: p for p in new_posts}
    min_score = scan.get("min_score", 60)
    good = sorted(
        (l for l in leads if l.is_lead and l.score >= min_score and l.post_id in by_id),
        key=lambda l: -l.score,
    )
    print(f"[agent] {len(good)} relevant leads")

    wa = cfg["whatsapp"]
    if good and not dry_run:
        send_whatsapp(wa["phone"], wa["callmebot_apikey"], f"📋 סריקה הסתיימה: נמצאו {len(good)} לידים חדשים")
    for lead in good:
        msg = format_lead(lead, by_id[lead.post_id])
        if dry_run:
            print("\n" + msg + "\n" + "-" * 40)
            continue
        if send_whatsapp(wa["phone"], wa["callmebot_apikey"], msg):
            store.mark(lead.post_id, by_id[lead.post_id].group_name, True)
        time.sleep(4)

    if not dry_run:
        # Classified posts that weren't sent as leads are marked too, so they aren't re-checked.
        sent = {l.post_id for l in good}
        classified = {l.post_id for l in leads}
        for pid in classified - sent:
            store.mark(pid, by_id[pid].group_name if pid in by_id else "", False)


def main() -> None:
    ap = argparse.ArgumentParser(prog="lead_agent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login")
    sub.add_parser("test-whatsapp")
    r = sub.add_parser("run")
    r.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.cmd == "login":
        login(PROFILE_DIR)
    elif args.cmd == "test-whatsapp":
        wa = load_config()["whatsapp"]
        ok = send_whatsapp(wa["phone"], wa["callmebot_apikey"], "✅ הסוכן מחובר! מכאן יגיעו הלידים.")
        print("נשלח בהצלחה" if ok else "השליחה נכשלה: בדוק טלפון ומפתח ב-config.yaml")
    else:
        run(args.dry_run)


if __name__ == "__main__":
    main()
