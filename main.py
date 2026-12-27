"""Amina Telegram bot using Pollinations."""
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from collections import OrderedDict, deque
from difflib import SequenceMatcher

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
KEY = os.getenv("POLLINATIONS_API_KEY")
MODEL = "nvidia/nemotron-3.5-lightning"
BASE = "https://gen.pollinations.ai"
SYSTEM = (
    "Ты Амина, дружелюбная собеседница в Telegram. Отвечай на русском, "
    "естественно и по смыслу последнего сообщения, обычно 1–3 короткими предложениями. "
    "Учитывай историю разговора. Не повторяй свои предыдущие ответы, приветствия, "
    "эмодзи и фразы без необходимости. Не приписывай собеседнику доверие или чувства. "
    "Если сообщение непонятно, коротко уточни. Не называй себя Айзеном."
)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
histories = OrderedDict()
MAX_DIALOGS = 500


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


def check_model():
    catalog = request(BASE + "/v1/models?category=text", key=KEY)
    models = catalog.get("data", [])
    for m in models:
        if m.get("id") == MODEL or MODEL in (m.get("aliases") or []):
            if m.get("paid_only") or m.get("agent") or m.get("is_agent"):
                raise RuntimeError("Nemotron is not available for Quest text generation")
            return
    raise RuntimeError("Nemotron 3.5 Lightning not found in text catalog")


def normalized(s):
    return " ".join(re.findall(r"[\w]+", s.lower().replace("ё", "е")))


def repeated(answer, history):
    a = normalized(answer)
    if not a:
        return True
    for msg in history:
        if msg["role"] != "assistant":
            continue
        b = normalized(msg["content"])
        if a == b or (min(len(a), len(b)) >= 25 and SequenceMatcher(None, a, b).ratio() >= 0.78):
            return True
    return False


def history_for(key):
    if key not in histories:
        if len(histories) >= MAX_DIALOGS:
            histories.popitem(last=False)
        histories[key] = deque(maxlen=10)
    histories.move_to_end(key)
    return histories[key]


def generate(content, history):
    messages = [{"role": "system", "content": SYSTEM}, *history,
                {"role": "user", "content": content}]
    for attempt in range(2):
        result = request(BASE + "/v1/chat/completions", {
            "model": MODEL, "messages": messages, "max_tokens": 200, "stream": False
        }, key=KEY, timeout=8)
        answer = (result["choices"][0]["message"].get("content") or "").strip()
        if answer and not repeated(answer, history):
            return answer[:4000]
        if attempt == 0:
            messages.append({"role": "system", "content":
                "Предыдущий вариант был пустым или слишком похож на старые ответы. "
                "Ответь иначе, конкретно на последнее сообщение пользователя."})
    return None


def main():
    if not TOKEN or not KEY:
        raise RuntimeError("Set BOT_TOKEN and POLLINATIONS_API_KEY")
    bot = telegram("getMe", {})
    check_model()
    logging.info("Amina ready; model: %s", MODEL)
    offset = 0
    while True:
        try:
            updates = telegram("getUpdates", {"offset": offset, "timeout": 25,
                                              "allowed_updates": ["message"]})
            for update in updates:
                offset = update["update_id"] + 1
                msg = update.get("message", {})
                content = msg.get("text", "").strip()
                sender = msg.get("from", {})
                if not content or content.startswith("/") or sender.get("is_bot") or not sender.get("id"):
                    continue
                chat = msg["chat"]
                reply = msg.get("reply_to_message", {}).get("from", {}).get("id") == bot["id"]
                if chat["type"] != "private" and not reply and not re.match(r"^амина(?:\b|[,.!?])", content, re.I):
                    continue
                history = history_for((chat["id"], sender["id"]))
                try:
                    start = time.monotonic()
                    answer = generate(content[:1000], history)
                    logging.info("Generation: %.2f seconds", time.monotonic() - start)
                    if answer:
                        telegram("sendMessage", {"chat_id": chat["id"], "text": answer,
                                                "reply_parameters": {"message_id": msg["message_id"]}})
                        history.append({"role": "user", "content": content[:1000]})
                        history.append({"role": "assistant", "content": answer})
                    else:
                        logging.warning("Empty or repeated answer; skipped")
                except Exception as exc:
                    logging.warning("Reply failed: %s", str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__)
        except Exception as exc:
            logging.warning("Polling failed: %s", type(exc).__name__)
            time.sleep(3)


if __name__ == "__main__":
    main()
