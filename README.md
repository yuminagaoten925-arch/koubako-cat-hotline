# Koubako Cat Hotline — Taisho, The Voice-First NPC 🐾☎️

**Track 2: The Voice-First NPC — Twilio Voice AI Hackathon (2026–2027)**

Call a rainy December cat café in Osaka after hours. The human staff stepped out, so **Taisho (大将)** — an 11-year-old solid blue-grey veteran tomcat — knocked the shop phone off the hook and answered it himself.

He does **not** understand corporate jargon, modern tech, or human therapy clichés. He translates **every human problem** strictly through **Five Feline Yardsticks**:
1. **Territory (地盘)** — *Someone stepped into your sunny spot or cardboard box.*
2. **Scent (气味)** — *Someone smells suspicious.*
3. **Food (食物)** — *Empty bowl or late treats.*
4. **Warmth (温度)** — *December rain is cold; find the electric heater.*
5. **Rank (地位)** — *Who gets the highest shelf by the window.*

---

## Voice-First Features Built on Twilio

* **Real-Time Low-Latency Streaming (`Twilio ConversationRelay`)**: Streams Google Gemini tokens chunk-by-chunk directly over WebSocket (`/ws`) to Twilio's Neural TTS for crisp, natural conversational pacing.
* **Native Barge-In Handling (`interrupt`)**: Cut Taisho off mid-sentence and he immediately stops streaming and reacts.
* **Secret Keypad Easter Egg (`DTMF 9`)**: Press **`9`** during the call to rattle the treat bag — Taisho instantly perks up (+25 affection).
* **Persistent Caller Memory (SQLite)**: Hang up and call back — Taisho remembers how many times you've called and what you complained about last time.
* **Salt-to-Purr Mood Engine + Twilio SMS Prescription**: Start in deadpan *Salt-Response (塩対応)*; warm Taisho up (55+ affection or 3 turns) and he quietly texts your phone an official **Taisho Cat Prescription** via Twilio Programmable Messaging!
* **Bilingual EN / Osaka-ben (`en-US` & `ja-JP`)**: Default English for global callers, with seamless Osaka-dialect Japanese mode.
* **Live Koubako Switchboard Dashboard (`/`)**: Watch live transcripts, active feline yardsticks, the Salt-to-Purr mood gauge, and trigger an instant **"Call Me Now"** outbound call directly from the browser.

---

## Architecture

```text
Caller Phone ──▶ Twilio Phone Number ──▶ POST /voice (TwiML <ConversationRelay>)
                                                │
                                                ▼
                                         WSS /ws (FastAPI)
                                           ├─ Google Gemini Streaming (google-genai)
                                           ├─ 5-Yardstick & Mood State Machine
                                           ├─ SQLite Returning-Caller Memory
                                           └─ Twilio SMS Prescription Trigger
                                                │
                                                ▼
                                    Live Switchboard UI (/)
```

---

## Quick Deploy (1-Click on Render.com — Free Tier)

1. Push this repository to GitHub.
2. On [Render.com](https://render.com), choose **New → Blueprint** and select your repo (`render.yaml` is pre-configured).
3. Set environment variables:
   - `GEMINI_API_KEY`
   - `TWILIO_ACCOUNT_SID`
   - `TWILIO_AUTH_TOKEN`
   - `TWILIO_PHONE_NUMBER`
   - `PUBLIC_BASE_URL` (your Render URL, e.g. `https://koubako-cat-hotline.onrender.com`)
4. In Twilio Console → Phone Numbers → your number → **Voice Configuration → A call comes in**:
   - Webhook URL: `https://your-app.onrender.com/voice` (`HTTP POST`)
5. Dial your Twilio number — or open `https://your-app.onrender.com/` and click **Call Me Now**!
