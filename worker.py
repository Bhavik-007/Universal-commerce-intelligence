# worker.py
import json
import re
import redis
import asyncio
from kafka import KafkaConsumer
from agent_workflow import build_processing_graph
from database import complete_interaction, ensure_chat_messages_table, fail_interaction, save_pending_interaction
from langchain_core.messages import AIMessage, HumanMessage
import traceback

redis_client = redis.Redis(host='localhost', port=, db=0, decode_responses=True)
STATS_BLOCK_PATTERN = re.compile(r"<stats>\s*(\[.*?\])\s*</stats>", re.IGNORECASE | re.DOTALL)


def split_content_and_stats(response: str) -> tuple[str, list[dict[str, str | int | float]]]:
    """Keep only well-formed numeric, source-backed stats out of chat content."""
    match = STATS_BLOCK_PATTERN.search(response)
    content = STATS_BLOCK_PATTERN.sub("", response).strip()
    if not match:
        return content, []
    try:
        candidates = json.loads(match.group(1))
    except json.JSONDecodeError:
        return content, []
    if not isinstance(candidates, list):
        return content, []

    stats = []
    for item in candidates[:10]:
        if not isinstance(item, dict):
            continue
        value = item.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        metric = str(item.get("metric", "")).strip()
        source = str(item.get("source", "")).strip()
        if not metric or not source.startswith(("http://", "https://")):
            continue
        stats.append({
            "Metric": metric[:100],
            "Value": value,
            "Unit": str(item.get("unit", "")).strip()[:40],
            "Source": source[:500],
        })
    return content, stats

consumer = KafkaConsumer(
    'enterprise-chat-incoming',
    bootstrap_servers=['localhost:9092'],
    auto_offset_reset='earliest',
    enable_auto_commit=False,
    group_id='enterprise-processing-cluster',
    value_deserializer=lambda x: json.loads(x.decode('utf-8'))
)

async def start_worker_loop():
    print("Initializing LangGraph processing engine...")
    try:
        ensure_chat_messages_table()
        graph = await build_processing_graph()
    except Exception as e:
        print(f"[CRITICAL ERROR] Failed to build LangGraph processing graph: {e}")
        traceback.print_exc()
        return

    print("Universal Control Center Worker running... Listening on topic: enterprise-chat-incoming")
    
    for event in consumer:
        status_key = None
        event_id = None
        try:
            data = event.value
            user_id = data["user_id"]
            # Messages accepted before the event-id rollout remain processable.
            event_id = data.get("event_id") or f"{event.topic}:{event.partition}:{event.offset}"
            conversation_id = data.get("conversation_id") or f"legacy-{user_id}"
            market_segment = data.get("market_segment", "B2C Retail")
            message_text = data["message"]
            image_base64 = data.get("image")

            print(f"[EVENT RECEIVED] User: {user_id} | Conversation: {conversation_id} | Message: {message_text[:30]}...")

            # Cache is scoped to the conversation, never merely the user.
            session_key = f"session:{user_id}:{conversation_id}"
            meta_key = f"meta:{user_id}:{conversation_id}"
            status_key = f"event-status:{event_id}"
            redis_client.set(status_key, json.dumps({"status": "processing"}), ex=7200)
            
            raw_history = redis_client.get(session_key)
            history = json.loads(raw_history) if raw_history else []
            prior_messages = []
            for message in history[-12:]:
                if message["role"] == "assistant":
                    prior_messages.append(AIMessage(content=message["content"]))
                else:
                    prior_messages.append(HumanMessage(content=message["content"]))

            save_pending_interaction(
                event_id=event_id,
                conversation_id=conversation_id,
                user_id=user_id,
                user_message=message_text,
            )
            history.append({"role": "user", "content": message_text})

            # Build multimodal payload if an image was provided/pasted
            if image_base64:
                human_content = [
                    {"type": "text", "text": message_text},
                    {"type": "image_url", "image_url": f"data:image/jpeg;base64,{image_base64}"}
                ]
            else:
                human_content = message_text

            initial_state = {
                "messages": [*prior_messages, HumanMessage(content=human_content)],
                "user_id": user_id,
                "market_segment": market_segment,
                "intent": "",
                "sentiment": "",
                "pitch": ""
            }
            
            # Invoke the LangGraph framework
            result = await graph.ainvoke(initial_state)
            assistant_pitch, statistics = split_content_and_stats(result.get("pitch", "No response generated."))
            
            complete_interaction(event_id=event_id, llm_response=assistant_pitch)

            history.append({"role": "assistant", "content": assistant_pitch})
            
            redis_client.set(session_key, json.dumps(history), ex=7200)
            redis_client.set(meta_key, json.dumps({
                "intent": result.get("intent", "GeneralQuery"),
                "sentiment": result.get("sentiment", "Neutral"),
                "pitch": assistant_pitch,
                "statistics": statistics,
            }), ex=7200)
            redis_client.set(status_key, json.dumps({"status": "completed"}), ex=7200)
            consumer.commit()
            
            print(f"[PROCESSED] Successfully handled request for User: {user_id} | Conversation: {conversation_id}")
            
        except Exception as loop_err:
            print(f"[WORKER ERROR] Exception processing event message: {loop_err}")
            if status_key:
                redis_client.set(status_key, json.dumps({"status": "failed", "detail": str(loop_err)}), ex=7200)
            if event_id:
                try:
                    fail_interaction(event_id=event_id, error_detail=str(loop_err))
                except Exception as persistence_error:
                    print(f"[SQL ERROR] Could not record failed interaction: {persistence_error}")
            traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(start_worker_loop())
