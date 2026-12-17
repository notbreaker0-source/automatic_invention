import asyncio
import json
import os
import re
import requests
import edge_tts

SUBREDDIT = "tifu"
SEEN_FILE = "seen_ids.json"
VOICE = "en-US-ChristopherNeural"
HEADERS = {
    # Use a descriptive custom User-Agent rather than a generic browser string
    "User-Agent": "python:cozy-shorts-pipeline:v0.1 (by /u/your_reddit_username)"
}


def load_seen_ids() -> list[str]:
    if not os.path.exists(SEEN_FILE):
        return []
    with open(SEEN_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_seen_ids(seen_ids: list[str]) -> None:
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(seen_ids, f, indent=2)


def clean_text(text: str) -> str:
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def fetch_next_story(seen_ids: list[str]) -> dict | None:
    url = f"https://www.reddit.com/r/{SUBREDDIT}/top.json?t=day&limit=25"
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    posts = resp.json().get("data", {}).get("children", [])

    for item in posts:
        post = item.get("data", {})
        post_id = post.get("id")
        selftext = clean_text(post.get("selftext", ""))
        title = clean_text(post.get("title", ""))

        if not post_id or post_id in seen_ids or post.get("over_18"):
            continue
        if len(selftext) < 120:
            continue

        # Trim to roughly ~650 chars so the Short stays brisk and punchy
        script = f"{title}. {selftext[:650]}"
        return {"id": post_id, "title": title, "script": script}

    return None


async def synthesize_voice_and_subs(text: str, mp3_path: str, srt_path: str) -> None:
    communicate = edge_tts.Communicate(text=text, voice=VOICE, rate="+10%")
    submaker = edge_tts.SubMaker()

    with open(mp3_path, "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                submaker.feed(chunk)

    with open(srt_path, "w", encoding="utf-8") as srt_file:
        srt_file.write(submaker.get_srt())


async def main() -> None:
    seen_ids = load_seen_ids()
    story = fetch_next_story(seen_ids)

    if not story:
        print("No new eligible stories found today.")
        return

    with open("story_meta.json", "w", encoding="utf-8") as f:
        json.dump({"id": story["id"], "title": story["title"]}, f, indent=2)

    await synthesize_voice_and_subs(story["script"], "voiceover.mp3", "captions.srt")
    seen_ids.append(story["id"])
    save_seen_ids(seen_ids)
    print(f"Prepared story {story['id']}: {story['title']}")


if __name__ == "__main__":
    asyncio.run(main())
