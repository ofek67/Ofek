"""Reads recent posts from Facebook groups using your own logged-in browser session.

Facebook offers no API for reading groups, so this opens a real Chromium window with a
saved profile (you log in once by hand) and reads the group feed like you would.
Keep the pace slow: few groups, a few runs a day.
"""
import hashlib
import random
import re
from dataclasses import dataclass
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, sync_playwright

POST_LINK_RE = re.compile(r"/groups/[^/]+/(?:posts|permalink)/(\d+)|story_fbid=(\d+)")
SEE_MORE_RE = re.compile(r"^(See more|ראה עוד|עוד|הצג עוד)$")


@dataclass
class Post:
    post_id: str
    group_name: str
    text: str
    url: str


def open_context(p, profile_dir: Path, headless: bool) -> BrowserContext:
    return p.chromium.launch_persistent_context(
        user_data_dir=str(profile_dir),
        headless=headless,
        locale="he-IL",
        viewport={"width": 1280, "height": 900},
    )


def login(profile_dir: Path) -> None:
    """Opens a browser so you can log into Facebook once; the session is saved."""
    with sync_playwright() as p:
        ctx = open_context(p, profile_dir, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.facebook.com/")
        input("התחבר לפייסבוק בחלון שנפתח, ואז חזור לכאן ולחץ Enter... ")
        ctx.close()


def _pause(page: Page, lo: float = 1.5, hi: float = 4.0) -> None:
    page.wait_for_timeout(int(random.uniform(lo, hi) * 1000))


def _expand_see_more(page: Page) -> None:
    for btn in page.get_by_role("button", name=SEE_MORE_RE).all()[:30]:
        try:
            btn.click(timeout=1500)
            page.wait_for_timeout(200)
        except Exception:
            pass


def _post_link(article) -> tuple[str | None, str | None]:
    hrefs = article.evaluate("el => Array.from(el.querySelectorAll('a[href]')).map(a => a.href)")
    for h in hrefs:
        m = POST_LINK_RE.search(h)
        if m:
            return (m.group(1) or m.group(2)), h.split("?")[0] if "story_fbid" not in h else h
    return None, None


def _reveal_timestamp_links(article) -> None:
    # Facebook fills in the real post link only when the timestamp is hovered.
    for a in article.locator("a[role='link']").all()[:8]:
        try:
            label = (a.inner_text(timeout=500) or "").strip()
            if 0 < len(label) <= 20:
                a.hover(timeout=800)
        except Exception:
            pass


def scrape_group(ctx: BrowserContext, name: str, url: str, scrolls: int) -> list[Post]:
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    sep = "&" if "?" in url else "?"
    page.goto(f"{url.rstrip('/')}{sep}sorting_setting=CHRONOLOGICAL", wait_until="domcontentloaded")
    _pause(page, 3, 5)

    for _ in range(scrolls):
        page.mouse.wheel(0, random.randint(2200, 3200))
        _pause(page)
    _expand_see_more(page)

    articles = page.locator("div[role='feed'] div[aria-posinset]").all()
    if not articles:
        articles = page.locator("div[role='article']").all()

    posts: list[Post] = []
    for art in articles:
        try:
            text = art.inner_text(timeout=2000).strip()
        except Exception:
            continue
        if len(text) < 20:
            continue
        pid, link = _post_link(art)
        if not pid:
            _reveal_timestamp_links(art)
            pid, link = _post_link(art)
        if not pid:
            pid = "h" + hashlib.sha1(text[:500].encode()).hexdigest()[:16]
        posts.append(Post(post_id=pid, group_name=name, text=text[:3000], url=link or url))
    return posts


def scrape_all(profile_dir: Path, groups: list[dict], scrolls: int, headless: bool) -> list[Post]:
    out: list[Post] = []
    with sync_playwright() as p:
        ctx = open_context(p, profile_dir, headless)
        try:
            for g in groups:
                print(f"[facebook] scanning: {g['name']}")
                try:
                    found = scrape_group(ctx, g["name"], g["url"], scrolls)
                    print(f"[facebook]   {len(found)} posts")
                    out.extend(found)
                except Exception as e:
                    print(f"[facebook]   error: {e}")
                ctx.pages[0].wait_for_timeout(random.randint(5000, 12000))
        finally:
            ctx.close()
    return out
