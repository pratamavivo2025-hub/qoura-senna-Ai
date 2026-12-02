import json
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

ENRAI_URL = "https://enrai.web.id/v1/chat/completions"
TAVILY_URL = "https://api.tavily.com/search"
MODEL = os.getenv("ENRAI_MODEL", "Deepseek")
TIMEZONE = ZoneInfo("Asia/Jakarta")

# Sesuaikan daftar topik & query pantauan pagi lo
WATCHLIST = [
    {"topic": "Investasi & Pasar Modal", "query": "berita pasar modal global dan saham hari ini"},
    {"topic": "Ekonomi", "query": "indikator ekonomi inflasi suku bunga kebijakan terbaru"},
    {"topic": "Pemrograman", "query": "rilis terbaru AI agent LLM developer tools"},
]


def now_wib() -> str:
    return datetime.now(TIMEZONE).strftime("%d %b %Y · %H:%M WIB")


def get_env(name: str) -> str:
    return os.getenv(name, "").strip()


def search_tavily(query: str, topic: str) -> list[dict]:
    api_key = get_env("TAVILY_API_KEY")
    if not api_key:
        return []
    try:
        resp = requests.post(
            TAVILY_URL,
            json={
                "api_key": api_key,
                "query": f"{query}\nKonteks: {topic}",
                "search_depth": "advanced",
                "topic": "general",
                "max_results": 4,
                "include_answer": False,
                "include_raw_content": False,
            },
            timeout=30,
        )
        if not resp.ok:
            return []
        items = resp.json().get("results", [])
        return [
            {
                "id": f"S{idx + 1}",
                "title": item.get("title") or "Tanpa judul",
                "url": item.get("url") or "",
                "content": (item.get("content") or "")[:500],
                "published_date": item.get("published_date"),
            }
            for idx, item in enumerate(items)
        ]
    except requests.RequestException:
        return []


def call_enrai(system_prompt: str, user_prompt: str, temperature: float = 0.25, max_tokens: int = 1800) -> str:
    api_key = get_env("ENRAI_API_KEY")
    if not api_key:
        raise RuntimeError("ENRAI_API_KEY belum diatur.")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    for attempt in range(2):
        resp = requests.post(ENRAI_URL, headers=headers, json=payload, timeout=120)
        if resp.ok:
            break
        if resp.status_code in (429, 502) and attempt == 0:
            time.sleep(3)
            continue
        raise RuntimeError(f"Enrai HTTP {resp.status_code}: {resp.text[:250]}")

    data = resp.json()
    choices = data.get("choices", [])
    if not choices:
        raise RuntimeError("Enrai tidak mengembalikan choices.")
    content = (choices[0].get("message") or {}).get("content", "")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Respons model kosong.")
    return content.strip()


def send_telegram(text: str) -> None:
    token = get_env("TELEGRAM_BOT_TOKEN")
    chat_id = get_env("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        raise RuntimeError("TELEGRAM_BOT_TOKEN atau TELEGRAM_CHAT_ID belum diatur.")

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    for i in range(0, len(text), 3900):
        chunk = text[i : i + 3900]
        resp = requests.post(
            url,
            json={"chat_id": chat_id, "text": chunk, "disable_web_page_preview": True},
            timeout=30,
        )
        resp.raise_for_status()


def run_proactive_agent() -> None:
    timestamp = now_wib()
    collected = []

    for watch in WATCHLIST:
        results = search_tavily(watch["query"], watch["topic"])
        collected.append({
            "topic": watch["topic"],
            "query": watch["query"],
            "sources": results,
        })

    system_prompt = (
        "Kamu adalah Proactive Personal AI Agent untuk morning briefing. "
        "Tugasmu: menyaring informasi paling relevan dari hasil pantauan, membuang noise, "
        "memisahkan fakta dari asumsi/inferensi, dan menyapa pengguna di pagi hari dengan "
        "ringkas, jelas, dan actionable dalam Bahasa Indonesia. "
        "Jangan mengarang URL atau angka yang tidak ada di sumber."
    )

    user_prompt = f"""
Waktu saat ini: {timestamp}

Data pantauan internet:
{json.dumps(collected, ensure_ascii=False, indent=2)}

Susun sapaan pagi dengan struktur:
1. Sapaan pagi hangat & ringkas + waktu WIB
2. Sinyal Utama Hari Ini (maksimal 3-5 poin paling penting, sertakan [S1], [S2], dst. jika ada sumber)
3. Yang Perlu Diwaspadai / Ketidakpastian
4. 1 Fokus atau Langkah Singkat Hari Ini
"""

    briefing = call_enrai(system_prompt, user_prompt)
    send_telegram(briefing)
    print("Morning briefing berhasil dikirim.")


if __name__ == "__main__":
    run_proactive_agent()
