"""Koubako Cat Hotline — FastAPI Server for Twilio ConversationRelay + Google Gemini.

Features:
- POST /voice: Returns Twilio <Connect><ConversationRelay> TwiML for incoming/outgoing calls.
- WS /ws: Real-time Twilio ConversationRelay handler with Gemini token streaming & instant barge-in cancellation.
- POST /api/call-me: One-click outbound call trigger so Devpost judges can test Taisho live on their phone!
- POST /api/simulate: Interactive web-based chat preview for instant testing even before plugging in Twilio keys.
- GET /api/state: Live Koubako Switchboard state (active calls, transcript, mood gauge, active yardstick).
"""

from __future__ import annotations

import asyncio
import json
import os
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types
from pydantic import BaseModel
from twilio.rest import Client as TwilioClient

from .memory import get_or_create_caller, init_db, update_caller_state
from .taisho_persona import (
    build_cat_prescription_sms,
    build_system_instruction,
    build_welcome_greeting,
    detect_yardstick,
    mood_stage_from_affection,
    strip_markdown_for_tts,
    update_affection,
)

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER", "")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
DEFAULT_LANGUAGE = os.getenv("DEFAULT_LANGUAGE", "en-US")

app = FastAPI(
    title="Koubako Cat Hotline — Twilio Voice-First NPC",
    version="1.0.0",
)

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# In-memory live switchboard telemetry for the dashboard UI
LIVE_EVENTS: deque[dict[str, Any]] = deque(maxlen=60)
LIVE_STATUS: dict[str, Any] = {
    "activeCallSid": None,
    "callerLabel": "Waiting for ring...",
    "language": DEFAULT_LANGUAGE,
    "affection": 15,
    "moodLabel": "Salt-Response (塩対応)",
    "activeYardstick": "Territory",
    "turnCount": 0,
    "prescriptionSent": False,
}


def _get_gemini_client() -> genai.Client | None:
    if not GEMINI_API_KEY:
        return None
    return genai.Client(api_key=GEMINI_API_KEY)


def _get_twilio_client() -> TwilioClient | None:
    if not (TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN):
        return None
    return TwilioClient(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)


def _record_event(role: str, text: str, yardstick: str, affection: int) -> None:
    mood_label, _ = mood_stage_from_affection(affection)
    LIVE_STATUS["affection"] = affection
    LIVE_STATUS["moodLabel"] = mood_label
    LIVE_STATUS["activeYardstick"] = yardstick
    LIVE_EVENTS.append(
        {
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M:%S"),
            "role": role,
            "text": text,
            "yardstick": yardstick,
            "affection": affection,
            "moodLabel": mood_label,
        }
    )


def _maybe_send_prescription_sms(to_phone: str, yardstick: str, summary: str, language: str) -> bool:
    client = _get_twilio_client()
    if not client or not TWILIO_PHONE_NUMBER or not to_phone or not to_phone.startswith("+"):
        return False
    try:
        body = build_cat_prescription_sms(yardstick, summary, language)
        client.messages.create(body=body, from_=TWILIO_PHONE_NUMBER, to=to_phone)
        return True
    except Exception as exc:
        print(f"[SMS Error] {exc}")
        return False


def _resolve_ws_url(request: Request, language: str) -> str:
    if PUBLIC_BASE_URL:
        ws_base = PUBLIC_BASE_URL.replace("https://", "wss://").replace("http://", "ws://")
    else:
        host = request.headers.get("host", "localhost:8000")
        scheme = "wss" if request.url.scheme == "https" or "ngrok" in host or "onrender" in host else "ws"
        ws_base = f"{scheme}://{host}"
    return f"{ws_base}/ws?{urlencode({'lang': language})}"


@app.on_event("startup")
async def _startup() -> None:
    init_db()


@app.get("/", response_class=HTMLResponse)
async def dashboard() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "npc": "Taisho (Cat Cafe Koubako)",
        "geminiConfigured": bool(GEMINI_API_KEY),
        "twilioConfigured": bool(TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN and TWILIO_PHONE_NUMBER),
        "model": GEMINI_MODEL,
    }


@app.get("/api/state")
async def get_state() -> dict[str, Any]:
    return {
        "status": LIVE_STATUS,
        "events": list(LIVE_EVENTS),
        "twilioNumber": TWILIO_PHONE_NUMBER or "Configure TWILIO_PHONE_NUMBER in .env",
        "canOutboundCall": bool(TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN and TWILIO_PHONE_NUMBER),
    }


@app.api_route("/voice", methods=["GET", "POST"])
async def voice_webhook(request: Request, lang: str = DEFAULT_LANGUAGE) -> Response:
    """Twilio Voice Webhook returning ConversationRelay TwiML."""
    language = lang if lang in ("en-US", "ja-JP") else DEFAULT_LANGUAGE
    ws_url = _resolve_ws_url(request, language)

    # Pick natural Google Neural2 voice matching language
    voice = "ja-JP-Neural2-C" if language == "ja-JP" else "en-US-Journey-D"
    welcome = build_welcome_greeting({"visit_count": 1, "is_returning": False}, language)
    welcome_escaped = (
        welcome.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )

    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Connect>
    <ConversationRelay
      url="{ws_url}"
      language="{language}"
      ttsProvider="google"
      voice="{voice}"
      welcomeGreeting="{welcome_escaped}"
      interruptible="true"
      dtmfDetection="true"
    />
  </Connect>
</Response>"""
    return Response(content=twiml, media_type="application/xml")


class OutboundCallRequest(BaseModel):
    to_phone: str
    language: str = "en-US"


@app.post("/api/call-me")
async def trigger_outbound_call(payload: OutboundCallRequest, request: Request) -> JSONResponse:
    """Let Devpost judges enter their phone number and receive a live call from Taisho in 3 seconds."""
    client = _get_twilio_client()
    if not client or not TWILIO_PHONE_NUMBER:
        raise HTTPException(
            status_code=400,
            detail="Twilio credentials (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER) are not configured yet.",
        )

    phone = payload.to_phone.strip()
    if not phone.startswith("+") or len(phone) < 8:
        raise HTTPException(status_code=400, detail="Please enter a valid E.164 phone number (e.g. +14155551234 or +819012345678).")

    base = PUBLIC_BASE_URL or f"{request.url.scheme}://{request.headers.get('host', 'localhost:8000')}"
    voice_url = f"{base}/voice?{urlencode({'lang': payload.language})}"

    call = client.calls.create(
        to=phone,
        from_=TWILIO_PHONE_NUMBER,
        url=voice_url,
    )
    return JSONResponse({"ok": True, "callSid": call.sid, "message": "Taisho is dialing you right now..."})


class SimulateRequest(BaseModel):
    text: str
    language: str = "en-US"
    session_id: str = "web-demo"


SIM_SESSIONS: dict[str, dict[str, Any]] = {}


@app.post("/api/simulate")
async def simulate_turn(payload: SimulateRequest) -> JSONResponse:
    """Browser-based live simulator using the exact same Taisho persona & Gemini backend."""
    sid = payload.session_id or "web-demo"
    if sid not in SIM_SESSIONS:
        caller = get_or_create_caller(f"sim:{sid}")
        SIM_SESSIONS[sid] = {
            "caller": caller,
            "affection": caller["affection"],
            "yardstick": caller["last_yardstick"],
            "history": [],
            "turns": 0,
        }
    st = SIM_SESSIONS[sid]
    st["turns"] += 1
    st["yardstick"] = detect_yardstick(payload.text, st["yardstick"])
    st["affection"] = update_affection(st["affection"], payload.text, st["turns"])
    _record_event("caller", payload.text, st["yardstick"], st["affection"])

    reply = await _generate_taisho_reply_full(
        user_text=payload.text,
        history=st["history"],
        caller=st["caller"],
        affection=st["affection"],
        yardstick=st["yardstick"],
        turn_count=st["turns"],
        language=payload.language,
    )
    st["history"].append({"role": "user", "text": payload.text})
    st["history"].append({"role": "model", "text": reply})
    _record_event("taisho", reply, st["yardstick"], st["affection"])

    prescription = None
    if st["affection"] >= 55 or st["turns"] >= 3:
        prescription = build_cat_prescription_sms(st["yardstick"], payload.text, payload.language)

    update_caller_state(f"sim:{sid}", st["affection"], st["yardstick"], payload.text)
    mood_label, _ = mood_stage_from_affection(st["affection"])
    return JSONResponse(
        {
            "reply": reply,
            "yardstick": st["yardstick"],
            "affection": st["affection"],
            "moodLabel": mood_label,
            "prescriptionPreview": prescription,
        }
    )


async def _generate_taisho_reply_full(
    user_text: str,
    history: list[dict[str, str]],
    caller: dict[str, Any],
    affection: int,
    yardstick: str,
    turn_count: int,
    language: str,
) -> str:
    client = _get_gemini_client()
    if client is None:
        return (
            "Hmph. No Gemini key plugged in, so you're stuck with my raw cat wisdom: "
            f"this sounds like a {yardstick} problem. Find a warm cardboard box and bring treats."
        )

    sys_prompt = build_system_instruction(caller, affection, yardstick, turn_count, language)
    contents: list[types.Content] = []
    for h in history[-8:]:
        contents.append(types.Content(role=h["role"], parts=[types.Part.from_text(text=h["text"])]))
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))

    def _run_sync() -> str:
        resp = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=sys_prompt,
                temperature=0.85,
                max_output_tokens=160,
            ),
        )
        return strip_markdown_for_tts(resp.text or "Hmph... meow.")

    return await asyncio.to_thread(_run_sync)


async def _stream_taisho_to_twilio(
    websocket: WebSocket,
    cancel_event: asyncio.Event,
    user_text: str,
    history: list[dict[str, str]],
    caller: dict[str, Any],
    affection: int,
    yardstick: str,
    turn_count: int,
    language: str,
) -> str:
    """Stream Gemini response chunks directly to Twilio ConversationRelay with barge-in support."""
    client = _get_gemini_client()
    if client is None:
        fallback = (
            f"Hmph. Sounds like a {yardstick} problem to me. "
            "Sit near the heater for twenty minutes and bring snacks next time."
        )
        await websocket.send_text(json.dumps({"type": "text", "token": fallback, "last": True}))
        return fallback

    sys_prompt = build_system_instruction(caller, affection, yardstick, turn_count, language)
    contents: list[types.Content] = []
    for h in history[-8:]:
        contents.append(types.Content(role=h["role"], parts=[types.Part.from_text(text=h["text"])]))
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))

    queue: asyncio.Queue[str | None] = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def _producer() -> None:
        try:
            stream = client.models.generate_content_stream(
                model=GEMINI_MODEL,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=sys_prompt,
                    temperature=0.85,
                    max_output_tokens=160,
                ),
            )
            for chunk in stream:
                if cancel_event.is_set():
                    break
                text = getattr(chunk, "text", None)
                if text:
                    loop.call_soon_threadsafe(queue.put_nowait, text)
        except Exception as exc:
            loop.call_soon_threadsafe(queue.put_nowait, f"Hmph... lost my train of thought. ({type(exc).__name__})")
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    producer_task = asyncio.create_task(asyncio.to_thread(_producer))
    full_reply_parts: list[str] = []

    try:
        while True:
            if cancel_event.is_set():
                break
            chunk_text = await queue.get()
            if chunk_text is None:
                await websocket.send_text(json.dumps({"type": "text", "token": "", "last": True}))
                break
            cleaned = strip_markdown_for_tts(chunk_text)
            if cleaned:
                full_reply_parts.append(cleaned)
                await websocket.send_text(
                    json.dumps({"type": "text", "token": cleaned + " ", "last": False})
                )
    finally:
        cancel_event.set()
        await producer_task

    return " ".join(full_reply_parts).strip()


@app.websocket("/ws")
async def conversation_relay_ws(websocket: WebSocket) -> None:
    """Twilio ConversationRelay WebSocket endpoint."""
    await websocket.accept()
    language = websocket.query_params.get("lang", DEFAULT_LANGUAGE)

    call_sid = "unknown"
    caller_phone = "anonymous"
    caller: dict[str, Any] = {"visit_count": 1, "affection": 15, "last_yardstick": "Territory", "is_returning": False}
    affection = 15
    yardstick = "Territory"
    turn_count = 0
    prescription_sent = False
    history: list[dict[str, str]] = []
    active_task: asyncio.Task[str] | None = None
    cancel_event = asyncio.Event()

    try:
        while True:
            raw_msg = await websocket.receive_text()
            msg = json.loads(raw_msg)
            msg_type = msg.get("type")

            if msg_type == "setup":
                call_sid = msg.get("callSid", "unknown")
                caller_phone = msg.get("from") or msg.get("to") or "anonymous"
                caller = get_or_create_caller(caller_phone)
                affection = caller["affection"]
                yardstick = caller["last_yardstick"]

                LIVE_STATUS.update(
                    {
                        "activeCallSid": call_sid,
                        "callerLabel": f"Call #{caller['visit_count']} ({caller_phone[-4:] if len(caller_phone) >= 4 else caller_phone})",
                        "language": language,
                        "turnCount": 0,
                        "prescriptionSent": False,
                    }
                )
                greeting = build_welcome_greeting(caller, language)
                _record_event("taisho", greeting, yardstick, affection)

            elif msg_type == "prompt":
                user_text = (msg.get("voicePrompt") or "").strip()
                if not user_text:
                    continue

                # Cancel any in-flight stream if needed
                if active_task and not active_task.done():
                    cancel_event.set()
                    try:
                        await active_task
                    except Exception:
                        pass

                turn_count += 1
                LIVE_STATUS["turnCount"] = turn_count
                yardstick = detect_yardstick(user_text, yardstick)
                affection = update_affection(affection, user_text, turn_count)
                _record_event("caller", user_text, yardstick, affection)

                cancel_event = asyncio.Event()
                active_task = asyncio.create_task(
                    _stream_taisho_to_twilio(
                        websocket=websocket,
                        cancel_event=cancel_event,
                        user_text=user_text,
                        history=history,
                        caller=caller,
                        affection=affection,
                        yardstick=yardstick,
                        turn_count=turn_count,
                        language=language,
                    )
                )
                reply = await active_task
                if reply:
                    history.append({"role": "user", "text": user_text})
                    history.append({"role": "model", "text": reply})
                    _record_event("taisho", reply, yardstick, affection)

                # Once Taisho warms up (or after 3 turns), quietly text a Cat Prescription via Twilio SMS!
                just_sent = False
                if not prescription_sent and (affection >= 55 or turn_count >= 3):
                    if _maybe_send_prescription_sms(caller_phone, yardstick, user_text, language):
                        prescription_sent = True
                        just_sent = True
                        LIVE_STATUS["prescriptionSent"] = True
                        _record_event("system", f"Sent Taisho's {yardstick} Prescription SMS!", yardstick, affection)

                update_caller_state(
                    phone=caller_phone,
                    affection=affection,
                    last_yardstick=yardstick,
                    last_summary=user_text,
                    increment_prescription=just_sent,
                )

            elif msg_type == "interrupt":
                # Native Twilio ConversationRelay barge-in: immediately halt LLM streaming
                cancel_event.set()
                _record_event("system", "Caller interrupted Taisho mid-sentence (barge-in handled)", yardstick, affection)

            elif msg_type == "dtmf":
                digit = msg.get("digit")
                if digit == "9":
                    # Secret keypad Easter egg: press 9 to shake the treat bag!
                    affection = min(100, affection + 25)
                    msg_text = (
                        "Wait... was that the treat bag rattling? Alright, alright, you have my full attention."
                        if not language.startswith("ja")
                        else "ん？今おやつの袋の音せえへんかったか？しゃあないな、もうちょっと話聞いたるわ。"
                    )
                    await websocket.send_text(json.dumps({"type": "text", "token": msg_text, "last": True}))
                    _record_event("taisho", f"[DTMF 9 Treat Bag!] {msg_text}", "Food", affection)

            elif msg_type == "error":
                _record_event("system", f"Twilio error: {msg.get('description')}", yardstick, affection)

    except WebSocketDisconnect:
        LIVE_STATUS["activeCallSid"] = None
    except Exception as exc:
        print(f"[WS Error] {exc}")
        LIVE_STATUS["activeCallSid"] = None
