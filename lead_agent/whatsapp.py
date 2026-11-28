"""Sends WhatsApp messages to your own number through CallMeBot (free, personal use)."""
import time

import requests

CALLMEBOT_URL = "https://api.callmebot.com/whatsapp.php"


def send_whatsapp(phone: str, apikey: str, text: str, retries: int = 3) -> bool:
    for attempt in range(retries):
        try:
            r = requests.get(
                CALLMEBOT_URL,
                params={"phone": phone, "text": text, "apikey": apikey},
                timeout=30,
            )
            if r.ok and "error" not in r.text.lower():
                return True
            print(f"[whatsapp] failed ({r.status_code}): {r.text[:200]}")
        except requests.RequestException as e:
            print(f"[whatsapp] network error: {e}")
        time.sleep(5 * (attempt + 1))
    return False
