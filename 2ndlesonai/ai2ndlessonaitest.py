import os
import sys

try:
    import requests
except ImportError:
    raise SystemExit("Спочатку встановіть requests: pip install requests")

FALLBACK_API_KEY = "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"


def load_api_key():
    key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if key:
        return key

    key_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".openrouter_key")
    try:
        with open(key_file, encoding="utf-8") as file:
            return file.read().strip()
    except OSError:
        pass

    return FALLBACK_API_KEY


def main():
    api_key = load_api_key()
    if not api_key:
        raise SystemExit(
            "Немає ключа OpenRouter.\n"
            "Задайте змінну OPENROUTER_API_KEY або створіть файл .openrouter_key."
        )

    model = os.getenv("OPENROUTER_MODEL", "openrouter/auto")
    print("Тест OpenRouter. Введіть 'q' для виходу.")

    while True:
        user = input(": ").strip()
        if user.lower() in ("q", "quit", "exit"):
            break
        if not user:
            continue

        try:
            response = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": user}],
                },
                timeout=60,
            )
            response.raise_for_status()
            answer = response.json()["choices"][0]["message"]["content"]
            print("AI:", answer)
        except Exception as error:
            print("Помилка:", error)


if __name__ == "__main__":
    main()
