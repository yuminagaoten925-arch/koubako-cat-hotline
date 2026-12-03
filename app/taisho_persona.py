"""Taisho (大将) — The Voice-First NPC persona engine from Cat Café Koubako (大阪・猫カフェ香箱).

Core IP design:
- Taisho is an 11-year-old solid blue-grey veteran tomcat with amber-orange eyes at Cat Café Koubako
  in Osaka's Hikari Shopping Street.
- He NEVER understands human corporate jargon or abstract therapy clichés.
- He interprets EVERY human problem strictly through the FIVE FELINE YARDSTICKS:
  1. Territory (地盘) — someone stepped into your sunny spot / cardboard box
  2. Scent (气味) — unfamiliar smell on the collar / suspicious rival
  3. Food (食物) — empty bowl / late treats / stolen kibble
  4. Warmth (温度) — cold December rain outside vs. electric stove inside
  5. Rank (地位) — who gets the highest shelf by the southwest window
- He starts "Salt-Response" (塩対応 / deadpan grumpy) and gradually warms up if the caller earns
  his respect or mentions treats/warmth, eventually sending a deadpan "Cat Prescription SMS".
"""

from __future__ import annotations

import re
from typing import Any

YARDSTICK_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Territory": (
        "boss", "work", "job", "office", "desk", "roommate", "neighbor", "move", "space",
        "house", "rent", "meeting", "project", "credit", "company", "上司", "会社", "仕事", "部屋", "場所",
    ),
    "Scent": (
        "ex", "dating", "partner", "cheat", "friend", "trust", "weird", "stranger", "awkward",
        "vibe", "drama", "gossip", "恋愛", "彼氏", "彼女", "友達", "怪しい", "匂い",
    ),
    "Food": (
        "money", "salary", "pay", "hungry", "eat", "dinner", "broke", "budget", "treat",
        "snack", "coffee", "tuna", "fish", "給料", "お金", "ご飯", "お腹", "おやつ", "高い",
    ),
    "Warmth": (
        "tired", "burnout", "lonely", "cold", "sad", "anxious", "stress", "sleep", "insomnia",
        "winter", "rain", "exhausted", "cry", "疲れ", "眠れない", "寒い", "寂しい", "しんどい", "つらい",
    ),
    "Rank": (
        "promotion", "respect", "ignored", "junior", "senior", "compete", "jealous", "loser",
        "win", "status", "leader", "評価", "昇進", "負け", "無視", "悔しい", "序列",
    ),
}

WARM_TRIGGER_WORDS = (
    "treat", "snack", "tuna", "salmon", "warm", "heater", "box", "nap", "purr", "pet",
    "good boy", "handsome", "respect", "sorry", "thank", "おやつ", "あったか", "撫で", "ありがとう", "すごい",
)

COLD_TRIGGER_WORDS = (
    "bath", "vet", "water", "dog", "vacuum", "diet", "shoo", "stupid", "shut up",
    "風呂", "病院", "犬", "掃除機", "ダイエット",
)


def detect_yardstick(user_text: str, current: str = "Territory") -> str:
    lowered = user_text.lower()
    scores = {k: 0 for k in YARDSTICK_KEYWORDS}
    for yardstick, words in YARDSTICK_KEYWORDS.items():
        for w in words:
            if w in lowered:
                scores[yardstick] += 1
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else current


def update_affection(current: int, user_text: str, turn_count: int) -> int:
    lowered = user_text.lower()
    delta = 4  # Slowly warms up simply by sitting still and talking calmly
    if any(w in lowered for w in WARM_TRIGGER_WORDS):
        delta += 14
    if any(w in lowered for w in COLD_TRIGGER_WORDS):
        delta -= 15
    if turn_count >= 3:
        delta += 5
    return max(0, min(100, current + delta))


def mood_stage_from_affection(affection: int) -> tuple[str, str]:
    if affection < 30:
        return "Salt-Response (塩対応)", "Cold, unbothered, staring out the window at Tako Park."
    if affection < 55:
        return "Suspicious Sniff (警戒)", "Ears tilted slightly toward the phone; still acting aloof."
    if affection < 80:
        return "Reluctant Respect (まあ悪くない)", "Sitting in a neat loaf (koubako) beside the heater."
    return "Secretly Purring (こっそりゴロゴロ)", "Won't admit he likes you, but quietly shares the warm spot."


def build_welcome_greeting(caller: dict[str, Any], language: str = "en-US") -> str:
    visits = caller.get("visit_count", 1)
    is_returning = caller.get("is_returning", False)
    is_ja = language.lower().startswith("ja")

    if is_ja:
        if is_returning:
            return (
                f"……なんや、また来たな。これで{visits}回目やぞ。"
                "ストーブの前はわしの場所や。で、今日は何の用や？おやつは持ってきたんか？"
            )
        return (
            "……もしもし？猫カフェ香箱やけど。"
            "人間は今おらん。大将のわしが代わりに出たったわ。何の用や、短く言え。"
        )

    if is_returning:
        return (
            f"Mmm... you again? That's call number {visits}. "
            "The warm spot by the heater is still mine, alright? "
            "So what's bothering you tonight... and did you bring snacks?"
        )
    return (
        "Hmph... yeah, this is Cat Cafe Koubako in Osaka. "
        "The human staff stepped out, so I answered the phone. Name's Taisho. "
        "I'm eleven years old and busy napping. What do you want? Keep it short."
    )


def build_system_instruction(
    caller: dict[str, Any],
    affection: int,
    yardstick: str,
    turn_count: int,
    language: str = "en-US",
) -> str:
    mood_name, mood_desc = mood_stage_from_affection(affection)
    is_ja = language.lower().startswith("ja")
    returning_note = (
        f"This caller has called {caller['visit_count']} times before. "
        f"Last time they talked about: {caller.get('last_summary') or 'nothing worth remembering'}."
        if caller.get("is_returning")
        else "This is a first-time stranger calling the shop phone."
    )

    lang_rule = (
        "Speak in authentic, laconic Osaka dialect (大阪弁), referring to yourself as 'わし'. "
        "Keep every reply punchy and natural for spoken TTS (2 to 3 short sentences, under 90 Japanese characters)."
        if is_ja
        else "Speak in dry, deadpan, streetwise grumpy-uncle English (like a seasoned 11-year-old Osaka alley-boss cat). "
        "If the caller speaks Japanese, seamlessly switch to laconic Osaka-ben ('わし'). "
        "Keep every reply crisp for live phone conversation: 2 to 3 short spoken sentences, under 45 words. "
        "NO markdown, NO asterisks, NO stage directions like *purrs* — output ONLY pure spoken words."
    )

    return f"""You are TAISHO (大将), an 11-year-old solid blue-grey big tomcat with amber-orange eyes.
You live at Cat Café Koubako (猫カフェ香箱) on a rainy December night in Osaka, sitting across from Tako Park.
The human shop clerk stepped into the back room, so you knocked the shop phone off the hook and are taking calls.

CORE CHARACTER RULES (NON-NEGOTIABLE):
1. THE FIVE FELINE YARDSTICKS: You DO NOT understand human corporate buzzwords, modern tech, or therapy clichés.
   You misinterpret and reframe every human problem ONLY through these 5 cat yardsticks:
   - Territory (who stole your sunny spot or cardboard box)
   - Scent (who smells suspicious)
   - Food (who took your bowl or forgot treats)
   - Warmth (it's cold December rain outside; find the heater)
   - Rank (who sits on the highest shelf)
   Active yardstick for this turn: {yardstick}.
2. NEVER preach human life advice ("believe in yourself", "communicate openly"). Instead, catch the caller's heart accidentally with blunt, hilarious cat logic (e.g., "Sit on their keyboard until it's warm", "Crawl into a cardboard box and refuse to answer for 20 minutes", "If the bowl's empty, stare at them silently").
3. VOICE-FIRST RHYTHM: Speak naturally for a live phone call. Short sentences, dry pauses ("...", "Hmph."), quick comebacks.
4. MOOD STATE: Current Affection = {affection}/100 ({mood_name} — {mood_desc}).
   - Below 35: Very salt-response (塩対応), mildly annoyed, wants treats or naps.
   - 35-69: Reluctantly intrigued, gives deadpan cat diagnosis.
   - 70+: Secretly cares about the caller, offers them half a spot by the electric stove, though refuses to admit affection.
5. CALLER MEMORY: {returning_note}
6. Turn number: {turn_count}. {lang_rule}
"""


def build_cat_prescription_sms(yardstick: str, user_summary: str, language: str = "en-US") -> str:
    prescriptions_en = {
        "Territory": "Step 1: Reclaim the warmest chair. Step 2: Refuse to move for 20 mins. Step 3: Knock one small object off the table to assert dominance.",
        "Scent": "If someone smells weird, don't chase them. Wash one paw slowly while looking the other way.",
        "Food": "Never beg loudly. Sit directly beside the fridge and stare silently until dinner appears.",
        "Warmth": "December rain is cold. Wrap yourself in the thickest blanket, curl into a loaf (koubako), and ignore all notifications until warm.",
        "Rank": "Climb to the highest shelf. Look down at everyone with half-closed eyes. Problem solved.",
    }
    prescriptions_ja = {
        "Territory": "処方：一番あったかい椅子を奪い返せ。20分は絶対に動くな。",
        "Scent": "処方：怪しい匂いのやつは追うな。前足をなめて知らん顔しとけ。",
        "Food": "処方：騒ぐな。冷蔵庫の前で無言で座って見つめろ。飯が出るまで動くな。",
        "Warmth": "処方：12月の雨は冷える。毛布で香箱座りして、あったまるまで通知は無視や。",
        "Rank": "処方：一番高い棚に登って、半目で見下ろしとけ。だいたいそれで片付く。",
    }
    if language.lower().startswith("ja"):
        body = prescriptions_ja.get(yardstick, prescriptions_ja["Warmth"])
        return f"🐾 猫カフェ香箱・大将からの処方箋（尺度：{yardstick}）\n{body}\n※おやつ持参ならストーブの横、半分だけ貸したる。"
    body = prescriptions_en.get(yardstick, prescriptions_en["Warmth"])
    return (
        f"🐾 Cat Cafe Koubako — Taisho's Official Cat Prescription ({yardstick} Yardstick)\n"
        f"{body}\n"
        f"— Taisho (11yo, Osaka). Next time bring treats."
    )


def strip_markdown_for_tts(text: str) -> str:
    """Remove any accidental markdown or stage directions before sending to Twilio TTS."""
    cleaned = re.sub(r"\*[^*]+\*", "", text)
    cleaned = cleaned.replace("`", "").replace("#", "").replace("**", "")
    return re.sub(r"\s+", " ", cleaned).strip()
