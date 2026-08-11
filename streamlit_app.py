import base64
import json
from datetime import datetime, timezone
from uuid import uuid4

import redis
import requests
import streamlit as st

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
FASTAPI_ENDPOINT = "http://localhost:8000/api/v1/chat/ingest"
FASTAPI_HEALTH_ENDPOINT = "http://localhost:8000/docs"  # lightweight reachability probe
REDIS_HOST = "localhost"
REDIS_PORT = 
APP_VERSION = "1.0.0"

redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0, decode_responses=True)

st.set_page_config(
    page_title="Universal Price Control Center",
    page_icon="🛰️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --------------------------------------------------------------------------
# Enterprise theme (CSS)
# --------------------------------------------------------------------------
st.markdown(
    """
    <style>
        :root {
            --uc-primary:   #1F4FD8;
            --uc-primary-d: #163AA0;
            --uc-accent:    #00C2A8;
            --uc-bg:        #F4F6FA;
            --uc-surface:   #FFFFFF;
            --uc-border:    #E3E7EF;
            --uc-text:      #1A2232;
            --uc-muted:     #6B7284;
            --uc-danger:    #D64545;
            --uc-warning:   #E0A72E;
            --uc-success:   #1FA971;
        }

        .stApp {
            background: var(--uc-bg);
        }

        /* Header banner */
        .uc-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 18px 26px;
            margin-bottom: 18px;
            border-radius: 14px;
            background: linear-gradient(120deg, var(--uc-primary) 0%, var(--uc-primary-d) 100%);
            color: white;
            box-shadow: 0 6px 18px rgba(31, 79, 216, 0.18);
        }
        .uc-header h1 {
            font-size: 1.45rem;
            margin: 0;
            font-weight: 700;
            letter-spacing: 0.2px;
        }
        .uc-header p {
            margin: 2px 0 0 0;
            font-size: 0.85rem;
            opacity: 0.85;
        }
        .uc-header .uc-badge {
            font-size: 0.72rem;
            font-weight: 600;
            padding: 4px 10px;
            border-radius: 999px;
            background: rgba(255, 255, 255, 0.16);
            border: 1px solid rgba(255, 255, 255, 0.3);
            letter-spacing: 0.4px;
        }

        /* Platform coverage strip */
        .uc-platform-strip {
            display: flex;
            align-items: center;
            gap: 10px;
            flex-wrap: wrap;
            background: var(--uc-surface);
            border: 1px solid var(--uc-border);
            border-radius: 12px;
            padding: 10px 16px;
            margin-bottom: 18px;
        }
        .uc-platform-strip .uc-strip-label {
            font-size: 0.72rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            color: var(--uc-muted);
            margin-right: 4px;
            white-space: nowrap;
        }
        .uc-chip {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-size: 0.78rem;
            font-weight: 600;
            color: var(--uc-text);
            background: var(--uc-bg);
            border: 1px solid var(--uc-border);
            border-radius: 999px;
            padding: 5px 12px;
        }
        .uc-chip svg {
            width: 15px;
            height: 15px;
            stroke: var(--uc-primary);
        }

        /* Section cards */
        .uc-card {
            background: var(--uc-surface);
            border: 1px solid var(--uc-border);
            border-radius: 12px;
            padding: 16px 18px;
            margin-bottom: 14px;
        }
        .uc-card h4 {
            margin: 0 0 10px 0;
            font-size: 0.95rem;
            color: var(--uc-text);
        }
        .uc-card .uc-caption {
            color: var(--uc-muted);
            font-size: 0.78rem;
        }

        /* Status pill */
        .uc-pill {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-size: 0.78rem;
            font-weight: 600;
            padding: 4px 10px;
            border-radius: 999px;
        }
        .uc-pill-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            display: inline-block;
        }
        .uc-pill-online   { background: rgba(31, 169, 113, 0.12); color: var(--uc-success); }
        .uc-pill-online .uc-pill-dot   { background: var(--uc-success); }
        .uc-pill-offline  { background: rgba(214, 69, 69, 0.12); color: var(--uc-danger); }
        .uc-pill-offline .uc-pill-dot  { background: var(--uc-danger); }
        .uc-pill-pending  { background: rgba(224, 167, 46, 0.14); color: var(--uc-warning); }
        .uc-pill-pending .uc-pill-dot  { background: var(--uc-warning); animation: uc-pulse 1.2s infinite; }

        @keyframes uc-pulse {
            0% { opacity: 1; }
            50% { opacity: 0.35; }
            100% { opacity: 1; }
        }

        /* Sidebar tweaks */
        section[data-testid="stSidebar"] {
            background: var(--uc-surface);
            border-right: 1px solid var(--uc-border);
        }
        section[data-testid="stSidebar"] h3 {
            font-size: 0.8rem;
            text-transform: uppercase;
            letter-spacing: 0.6px;
            color: var(--uc-muted);
            margin-top: 6px;
        }

        /* Footer */
        .uc-footer {
            margin-top: 24px;
            padding-top: 12px;
            border-top: 1px solid var(--uc-border);
            color: var(--uc-muted);
            font-size: 0.75rem;
            display: flex;
            justify-content: space-between;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


# --------------------------------------------------------------------------
# Health checks
# --------------------------------------------------------------------------
def check_redis_health() -> bool:
    try:
        return bool(redis_client.ping())
    except redis.RedisError:
        return False


def check_backend_health() -> bool:
    try:
        resp = requests.get(FASTAPI_HEALTH_ENDPOINT, timeout=1.5)
        return resp.status_code < 500
    except requests.RequestException:
        return False


def status_pill(label: str, is_online: bool) -> str:
    css_class = "uc-pill-online" if is_online else "uc-pill-offline"
    text = "Online" if is_online else "Offline"
    return f'<span class="uc-pill {css_class}"><span class="uc-pill-dot"></span>{label}: {text}</span>'


# --------------------------------------------------------------------------
# Header
# --------------------------------------------------------------------------
st.markdown(
    f"""
    <div class="uc-header">
        <div>
            <h1>Universal commerce intelligence</h1>
            <p>Real-time customer intent detection, sentiment analysis &amp; source-verified pricing</p>
        </div>
        <div class="uc-badge">ENTERPRISE &middot; v{APP_VERSION}</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# --------------------------------------------------------------------------
# Platform coverage strip (generic, unbranded icons — no third-party marks)
# --------------------------------------------------------------------------
_ICON_CART = '<svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/><path d="M1 1h4l2.7 13.4a2 2 0 0 0 2 1.6h9.7a2 2 0 0 0 2-1.6L23 6H6"/></svg>'
_ICON_STORE = '<svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 9l1.5-5h15L21 9"/><path d="M3 9v11h18V9"/><path d="M9 20v-6h6v6"/></svg>'
_ICON_TAG = '<svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20.6 12.4L12.7 20.3a2 2 0 0 1-2.83 0l-7.17-7.17a2 2 0 0 1 0-2.83L10.6 2.3a2 2 0 0 1 1.41-.6H19a2 2 0 0 1 2 2v6.7a2 2 0 0 1-.6 1.4z"/><circle cx="15.5" cy="7.5" r="1.5"/></svg>'
_ICON_GLOBE = '<svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15 15 0 0 1 0 20 15 15 0 0 1 0-20z"/></svg>'
_ICON_BOX = '<svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 8l-9-5-9 5 9 5 9-5z"/><path d="M3 8v8l9 5 9-5V8"/><path d="M12 13v8"/></svg>'
_ICON_CHAT = '<svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>'

_PLATFORM_CHIPS = [
    (_ICON_CART, "Marketplaces"),
    (_ICON_STORE, "D2C Storefronts"),
    (_ICON_BOX, "B2B / Wholesale"),
    (_ICON_TAG, "Price Comparison"),
    (_ICON_GLOBE, "Any Region"),
    (_ICON_CHAT, "Any Channel"),
]

st.markdown(
    '<div class="uc-platform-strip"><span class="uc-strip-label">Platform coverage</span>'
    + "".join(f'<span class="uc-chip">{icon}{label}</span>' for icon, label in _PLATFORM_CHIPS)
    + "</div>",
    unsafe_allow_html=True,
)

# --------------------------------------------------------------------------
# Sidebar
# --------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### Conversation Settings")
    user_id = st.text_input("Customer ID", value="USER-GLOBAL-001", max_chars=100)
    market_mode = st.selectbox("Market segment", ["B2C Retail", "B2B Wholesale"])

    if st.session_state.get("active_user_id") != user_id:
        st.session_state.active_user_id = user_id
        st.session_state.conversation_id = str(uuid4())
        st.session_state.pop("pending_event_id", None)

    if "conversation_id" not in st.session_state:
        st.session_state.conversation_id = str(uuid4())

    st.caption(f"Conversation ID: `{st.session_state.conversation_id[:8]}…`")

    if st.button("↻ Start new conversation", use_container_width=True):
        st.session_state.conversation_id = str(uuid4())
        st.session_state.pop("pending_event_id", None)
        st.rerun()

    st.divider()
    st.markdown("### System Status")
    redis_ok = check_redis_health()
    backend_ok = check_backend_health()
    st.markdown(status_pill("Redis Cache", redis_ok), unsafe_allow_html=True)
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
    st.markdown(status_pill("API Gateway", backend_ok), unsafe_allow_html=True)
    if not redis_ok or not backend_ok:
        st.warning("One or more backend services are unreachable. Live updates may be delayed.", icon="⚠️")

    st.divider()
    st.markdown("### About")
    st.caption(
        "Messages are queued via Kafka, processed by a LangGraph agent, "
        "and persisted to SQL Server. This dashboard reflects live state via Redis."
    )

conversation_id = st.session_state.conversation_id
session_key = f"session:{user_id}:{conversation_id}"
meta_key = f"meta:{user_id}:{conversation_id}"

chat_col, analytics_col = st.columns([2, 1])
chat_live_slot = chat_col.container()
analytics_live_slot = analytics_col.container()


# --------------------------------------------------------------------------
# Live conversation + analytics panel
# --------------------------------------------------------------------------
@st.fragment(run_every=1)
def render_live_conversation() -> None:
    """Poll the worker cache so replies appear without a manual refresh."""
    try:
        raw_history = redis_client.get(session_key)
        raw_metadata = redis_client.get(meta_key)
        chat_history = json.loads(raw_history) if raw_history else []
        meta_data = json.loads(raw_metadata) if raw_metadata else {}
        cache_error = None
    except redis.RedisError as exc:
        chat_history, meta_data = [], {}
        cache_error = str(exc)

    with chat_live_slot:
        st.markdown('<div class="uc-card">', unsafe_allow_html=True)
        header_l, header_r = st.columns([3, 1])
        with header_l:
            st.markdown(f"#### 💬 Product query stream")
            st.markdown(f'<span class="uc-caption">Market segment: <b>{market_mode}</b></span>', unsafe_allow_html=True)
        with header_r:
            st.markdown(
                f'<div style="text-align:right"><span class="uc-caption">{len(chat_history)} messages</span></div>',
                unsafe_allow_html=True,
            )

        if cache_error:
            st.error(f"Live conversation cache is unavailable: {cache_error}", icon="🚨")

        chat_container = st.container(height=440, border=True)
        with chat_container:
            if not chat_history:
                st.info("Send a product query or attach an image to begin.", icon="🛍️")
            for message in chat_history:
                avatar = "🧑‍💼" if message["role"] == "user" else "🤖"
                st.chat_message(message["role"], avatar=avatar).write(message["content"])

        pending_event_id = st.session_state.get("pending_event_id")
        if pending_event_id:
            try:
                raw_status = redis_client.get(f"event-status:{pending_event_id}")
                event_status = json.loads(raw_status) if raw_status else {"status": "queued"}
            except redis.RedisError:
                event_status = {"status": "queued"}

            status = event_status["status"]
            if status == "completed":
                st.success("Response generated and both messages are saved to SQL Server.", icon="✅")
                st.session_state.pop("pending_event_id", None)
            elif status == "failed":
                st.error(f"Processing failed. {event_status.get('detail', '')}", icon="🚨")
            else:
                st.markdown(
                    status_pill("Agent", False).replace("uc-pill-offline", "uc-pill-pending").replace("Offline", "Processing"),
                    unsafe_allow_html=True,
                )
                st.caption("⏳ Thinking and validating live sources…")

        st.markdown("</div>", unsafe_allow_html=True)

    with analytics_live_slot:
        st.markdown('<div class="uc-card">', unsafe_allow_html=True)
        st.markdown("#### 📊 Live Telemetry")
        m1, m2 = st.columns(2)
        m1.metric("Detected intent", meta_data.get("intent", "—"))
        m2.metric("Sentiment", meta_data.get("sentiment", "—"))
        st.markdown("</div>", unsafe_allow_html=True)

        st.markdown('<div class="uc-card">', unsafe_allow_html=True)
        st.markdown("#### ✅ Validated Response")
        pitch = meta_data.get("pitch")
        if pitch:
            st.markdown(pitch)
        else:
            st.caption("The validated response will appear automatically after processing.")
        st.markdown("</div>", unsafe_allow_html=True)

        statistics = meta_data.get("statistics", [])
        st.markdown('<div class="uc-card">', unsafe_allow_html=True)
        st.markdown("#### 🔢 Source-Backed Statistics")
        if statistics:
            st.dataframe(statistics, use_container_width=True, hide_index=True)
        else:
            st.caption("No validated numeric facts have been captured yet.")
        st.markdown("</div>", unsafe_allow_html=True)


render_live_conversation()

# --------------------------------------------------------------------------
# Input area
# --------------------------------------------------------------------------
with chat_col:
    st.markdown('<div class="uc-card">', unsafe_allow_html=True)
    st.markdown("#### 📎 New Message")
    upload_col, action_col = st.columns([2, 1])
    with upload_col:
        uploaded_file = st.file_uploader(
            "Attach product image", type=["png", "jpg", "jpeg"], label_visibility="collapsed"
        )
    with action_col:
        send_image = st.button(
            "🖼️ Analyze image", disabled=uploaded_file is None, use_container_width=True
        )
    user_message = st.chat_input("Search prices or ask a product question...")
    st.markdown("</div>", unsafe_allow_html=True)

    if user_message or send_image:
        message = user_message or "Identify this product from the image and find prices."
        image_base64 = (
            base64.b64encode(uploaded_file.getvalue()).decode("utf-8")
            if uploaded_file and send_image
            else None
        )
        try:
            response = requests.post(
                FASTAPI_ENDPOINT,
                json={
                    "user_id": user_id,
                    "conversation_id": conversation_id,
                    "message": message,
                    "image": image_base64,
                    "market_segment": market_mode,
                },
                timeout=15,
            )
            response.raise_for_status()
            st.session_state.pending_event_id = response.json()["event_id"]
            st.toast("Message queued for processing", icon="📨")
            st.rerun()
        except requests.RequestException as exc:
            st.error(f"Could not queue the message. Check the FastAPI gateway and Kafka. Details: {exc}", icon="🚨")

# --------------------------------------------------------------------------
# Footer
# --------------------------------------------------------------------------
st.markdown(
    f"""
    <div class="uc-footer">
        <span>Universal Price Control Center &middot; v{APP_VERSION}</span>
        <span>Session refreshed: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}</span>
    </div>
    """,
    unsafe_allow_html=True,
)