# app/api/conversations.py
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Optional
import uuid
from datetime import datetime
from app.services.elasticsearch_service import es_service

router = APIRouter(prefix="/api/conversations", tags=["conversations"])
es = es_service.client
INDEX = "sodis_conversations"

# Ensure index exists
if not es.indices.exists(index=INDEX):
    es.indices.create(index=INDEX)

class Message(BaseModel):
    role: str  # "user" or "assistant"
    content: str
    sources: Optional[list] = []
    timestamp: Optional[str] = None
    answer_id: Optional[str] = None  # for assistant responses

class Conversation(BaseModel):
    id: Optional[str] = None
    title: str
    messages: List[Message] = []
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

# ------------------- Endpoints -------------------

@router.post("/", response_model=Conversation)
def create_conversation(conv: Conversation):
    conv_id = str(uuid.uuid4())
    now = datetime.utcnow().isoformat()
    conv.id = conv_id
    conv.created_at = now
    conv.updated_at = now
    doc = conv.dict()
    es.index(index=INDEX, id=conv_id, document=doc)
    return conv

@router.get("/", response_model=dict)
def list_conversations():
    try:
        resp = es.search(
            index=INDEX,
            query={"match_all": {}},
            sort=[{"updated_at": {"order": "desc"}}],
            size=100
        )
        conversations = [hit["_source"] for hit in resp["hits"]["hits"]]
        return {"conversations": conversations}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/{conv_id}", response_model=Conversation)
def get_conversation(conv_id: str):
    try:
        resp = es.get(index=INDEX, id=conv_id)
        return resp["_source"]
    except:
        raise HTTPException(status_code=404, detail="Conversation not found")

@router.put("/{conv_id}", response_model=Conversation)
def add_message(conv_id: str, message: Message):
    """Add a new message to a conversation"""
    try:
        # Get current conversation
        resp = es.get(index=INDEX, id=conv_id)
        conv = resp["_source"]
    except:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Add timestamp if not provided
    message.timestamp = message.timestamp or datetime.utcnow().isoformat()
    
    # Generate answer_id for assistant messages
    if message.role == "assistant":
        message.answer_id = str(uuid.uuid4())
    
    # Append message
    conv["messages"].append(message.dict())
    conv["updated_at"] = message.timestamp
    
    # Save back to ES
    es.index(index=INDEX, id=conv_id, document=conv)
    return conv

@router.delete("/{conv_id}")
def delete_conversation(conv_id: str):
    try:
        es.delete(index=INDEX, id=conv_id)
        return {"success": True}
    except:
        raise HTTPException(status_code=404, detail="Conversation not found")
