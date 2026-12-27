"""Amina: Telegram bot with a local Qwen model (no Ollama)."""
import json
import logging
import os
from pathlib import Path
import time
import urllib.error
import urllib.request

from llama_cpp import Llama

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "models" / "qwen2.5-0.5b-instruct-q4_k_m.gguf"
MODEL_URL = ("https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/"
             "resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf")
TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
SYSTEM = ("Ты Амина, дружелюбная помощница в Telegram. "
          "Отвечай по-русски, коротко и по делу, обычно 1–3 предложениями.")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")


def telegram(method, payload, timeout=40):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            result = json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Telegram HTTP {exc.code}") from None
    except (OSError, ValueError):
        raise RuntimeError("Telegram request failed") from None
    if not result.get("ok"):
        raise RuntimeError("Telegram API error")
    return result["result"]


def load_model():
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    if not MODEL.exists():
        temp = MODEL.with_suffix(".part")
        logging.info("Downloading Qwen model (first startup only)")
        urllib.request.urlretrieve(MODEL_URL, temp)
        temp.replace(MODEL)
    logging.info("Loading local model")
    model = Llama(model_path=str(MODEL), n_ctx=1024, n_threads=max(1, int(os.getenv("AI_THREADS", "2"))),
                  n_batch=128, verbose=False)
    logging.info("Model ready")
    return model


def main():
    if not TOKEN:
        raise RuntimeError("Set BOT_TOKEN in Bothost environment variables")
    bot = telegram("getMe", {})
    username = bot["username"].lower()
    model = load_model()
    offset = 0
    logging.info("Amina is listening")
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
                if chat["type"] != "private" and not reply and ("@" + username) not in content.lower():
                    continue
                content = content[:1000]
                try:
                    start = time.monotonic()
                    result = model.create_chat_completion(
                        messages=[{"role": "system", "content": SYSTEM},
                                  {"role": "user", "content": content}],
                        max_tokens=64, temperature=0.7,
                    )
                    answer = (result["choices"][0]["message"]["content"] or "").strip()
                    logging.info("Generation: %.2f seconds", time.monotonic() - start)
                    if answer:
                        telegram("sendMessage", {"chat_id": chat["id"], "text": answer,
                                                "reply_parameters": {"message_id": msg["message_id"]}})
                except Exception as exc:
                    logging.warning("Reply failed: %s", type(exc).__name__)
        except Exception as exc:
            logging.warning("Polling failed: %s", type(exc).__name__)
            time.sleep(3)


if __name__ == "__main__":
    main()
