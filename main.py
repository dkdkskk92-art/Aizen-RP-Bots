"""Amina Telegram bot using Pollinations."""
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
KEY = os.getenv("POLLINATIONS_API_KEY")
MODEL = os.getenv("POLLINATIONS_MODEL", "").strip()
BASE = "https://gen.pollinations.ai"
SYSTEM = ("Ты Амина, дружелюбная помощница в Telegram. "
          "Отвечай по-русски, коротко и по делу, обычно 1–3 предложениями.")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")


def request(url, payload=None, key=None, timeout=10):
    headers = {"Content-Type": "application/json", "User-Agent": "AminaBot/1.0"}
    if key:
        headers["Authorization"] = "Bearer " + key
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}") from None
    except (OSError, ValueError):
        raise RuntimeError("Request failed") from None


def telegram(method, payload, timeout=40):
    result = request(f"https://api.telegram.org/bot{TOKEN}/{method}", payload, timeout=timeout)
    if not result.get("ok"):
        raise RuntimeError("Telegram API error")
    return result["result"]


def select_model():
    catalog = request(BASE + "/v1/models?category=text&free=true", key=KEY)
    models = [m for m in catalog.get("data", [])
              if not m.get("paid_only") and not m.get("required_safety")
              and not m.get("agent") and not m.get("is_agent")]
    if MODEL:
        if not any(m["id"] == MODEL or MODEL in m.get("aliases", []) for m in models):
            raise RuntimeError("POLLINATIONS_MODEL not in free text catalog")
        return MODEL
    if not models:
        raise RuntimeError("No free text models available")
    # Prefer healthy, non-reasoning models for short replies.
    models.sort(key=lambda m: (m.get("health", {}).get("status") != "healthy",
                               bool(m.get("reasoning")), m["id"]))
    return models[0]["id"]


def main():
    if not TOKEN or not KEY:
        raise RuntimeError("Set BOT_TOKEN and POLLINATIONS_API_KEY in environment")
    bot = telegram("getMe", {})
    model = select_model()
    logging.info("Amina ready; model: %s", model)
    offset = 0
    while True:
        try:
            updates = telegram("getUpdates", {"offset": offset, "timeout": 25,
                                              "allowed_updates": ["message"]})
            for update in updates:
                offset = update["update_id"] + 1
                msg = update.get("message", {})
                content = msg.get("text", "").strip()
                if not content or content.startswith("/") or msg.get("from", {}).get("is_bot"):
                    continue
                chat = msg["chat"]
                reply = msg.get("reply_to_message", {}).get("from", {}).get("id") == bot["id"]
                if chat["type"] != "private" and not reply and not re.match(r"^амина(?:\b|[,.!?])", content, re.I):
                    continue
                try:
                    start = time.monotonic()
                    result = request(BASE + "/v1/chat/completions", {
                        "model": model,
                        "messages": [{"role": "system", "content": SYSTEM},
                                     {"role": "user", "content": content[:1000]}],
                        "max_tokens": 100, "stream": False
                    }, key=KEY, timeout=8)
                    answer = (result["choices"][0]["message"]["content"] or "").strip()
                    logging.info("Generation: %.2f seconds", time.monotonic() - start)
                    if answer:
                        telegram("sendMessage", {"chat_id": chat["id"], "text": answer[:4000],
                                                "reply_parameters": {"message_id": msg["message_id"]}})
                except Exception as exc:
                    logging.warning("Reply failed: %s", str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__)
        except Exception as exc:
            logging.warning("Polling failed: %s", type(exc).__name__)
            time.sleep(3)


if __name__ == "__main__":
    main()
