# app.py
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from kafka import KafkaProducer
import json
from uuid import uuid4

app = FastAPI(title="Enterprise Messaging Ingestion Gateway", version="1.0.0")

producer = KafkaProducer(
    bootstrap_servers=[''],
    value_serializer=lambda v: json.dumps(v).encode('utf-8'),
    retries=5
)

class IngestPayload(BaseModel):
    user_id: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=10_000)
    image: str | None = None
    conversation_id: str | None = Field(default=None, max_length=64)
    market_segment: str = Field(default="B2C Retail", max_length=32)

@app.post("/api/v1/chat/ingest")
async def ingest_chat_message(payload: IngestPayload):
    try:
        event_packet = {
            "event_id": str(uuid4()),
            "conversation_id": payload.conversation_id or str(uuid4()),
            "user_id": payload.user_id,
            "message": payload.message,
            "image": payload.image,
            "market_segment": payload.market_segment,
        }
        producer.send('enterprise-chat-incoming', value=event_packet).get(timeout=10)
        return {
            "status": "queued",
            "event_id": event_packet["event_id"],
            "conversation_id": event_packet["conversation_id"],
            "detail": "Message successfully published to Kafka pipeline.",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Kafka Broker Error: {str(e)}")
