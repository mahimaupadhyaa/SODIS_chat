from fastapi import APIRouter
from app.services.ollama_service import ollama_service

router = APIRouter()

@router.post("/clear-conversation")
def clear_conversation():
    success = ollama_service.clear_conversation()
    return {"success": success, "message": "Conversation reset successfully!"}
