"""Uses Claude to decide which posts are real leads for your business and to draft a reply."""
from typing import Literal

import anthropic
from pydantic import BaseModel

from .facebook import Post

BATCH_SIZE = 15


class Lead(BaseModel):
    post_id: str
    is_lead: bool
    score: int  # 0-100: how likely this is a paying customer for *your* services
    event_type: Literal["יום הולדת", "בר מצווה", "בת מצווה", "חתונה", "יום כיף / אירוע חברה", "אחר", "לא ידוע"]
    event_date: str  # as written in the post, or "לא צוין"
    location: str
    kids_age_or_guests: str
    budget: str
    looking_for: str  # what the customer asks for, in one line
    what_to_offer: str  # which items from the catalog fit
    contact: str  # phone / "בפרטי" / "תגובה בפוסט"
    suggested_reply: str  # ready-to-send Hebrew message from you to the customer


class Batch(BaseModel):
    leads: list[Lead]


SYSTEM = """אתה עוזר מכירות לעסק שמשכיר משחקים אינטראקטיביים, סימולטורים ומתנפחים לאירועים.
תקבל פוסטים מקבוצות פייסבוק. סמן כליד (is_lead=true) רק פוסט שבו מישהו מחפש אטרקציות,
הפעלות, משחקים או מתנפחים לאירוע (בר/בת מצווה, יום הולדת, חתונה, יום כיף, אירוע חברה),
או שואל "מה עושים באירוע כדי שיהיה שמח" - ושהעסק יכול לספק לפי הקטלוג.
בר/בת מצווה = הכי חשוב (חבילת בר/בת מצווה). ימי הולדת לילדים = מתנפחים ומשחקים.
אל תסמן כליד: פרסומות של ספקים אחרים, המלצות על ספקים בלי בקשה, שאלות כלליות,
או בקשות לשירות שלא מופיע בקטלוג.
ציון 80+ = בקשה ברורה ודחופה לשירות שבקטלוג. 50-79 = כנראה רלוונטי. מתחת ל-50 = לא.
suggested_reply: הודעה קצרה, חמה ואישית בעברית (2-4 שורות) שבעל העסק ישלח ללקוח,
מתייחסת לפרטים בפוסט, מציעה פריט מתאים מהקטלוג ומזמינה לשיחה. בלי מחירים אם אין בקטלוג.
החזר תוצאה לכל post_id שקיבלת, באותו סדר."""


def classify(posts: list[Post], catalog: str, areas: list[str], model: str) -> list[Lead]:
    client = anthropic.Anthropic()
    results: list[Lead] = []
    system = [
        {"type": "text", "text": SYSTEM},
        {
            "type": "text",
            "text": f"<catalog>\n{catalog}\n</catalog>\nאזורי שירות: {', '.join(areas) or 'כל הארץ'}",
            "cache_control": {"type": "ephemeral"},
        },
    ]
    for i in range(0, len(posts), BATCH_SIZE):
        chunk = posts[i : i + BATCH_SIZE]
        body = "\n\n".join(
            f'<post id="{p.post_id}" group="{p.group_name}">\n{p.text}\n</post>' for p in chunk
        )
        try:
            resp = client.beta.messages.parse(
                model=model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": body}],
                output_format=Batch,
                output_config={"effort": "low"},
                betas=["server-side-fallback-2026-07-01"],
                extra_body={"fallbacks": "default"},
            )
        except anthropic.RateLimitError as e:
            print(f"[claude] rate limited, skipping batch: {e}")
            continue
        except anthropic.APIStatusError as e:
            print(f"[claude] API error {e.status_code}: {e.message}")
            continue
        except anthropic.APIConnectionError as e:
            print(f"[claude] connection error: {e}")
            continue
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            print(f"[claude] batch not classified (stop_reason={resp.stop_reason})")
            continue
        results.extend(resp.parsed_output.leads)
    return results
