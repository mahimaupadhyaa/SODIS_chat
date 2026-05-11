# app/api/feedback.py
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from datetime import datetime
from app.services.elasticsearch_service import es_service
import uuid
import json
import os

router = APIRouter(prefix="/api/feedback", tags=["Feedback"])
es = es_service.client
INDEX = "mantra_feedback"
LOCAL_FEEDBACK_DIR = "feedback_local"  # directory for daily feedback files

# Ensure feedback directory exists
os.makedirs(LOCAL_FEEDBACK_DIR, exist_ok=True)

# Ensure index exists
if not es.indices.exists(index=INDEX):
    es.indices.create(index=INDEX)

class Feedback(BaseModel):
    session_id: str = Field(..., description="Conversation ID")
    message_timestamp: str = Field(..., description="Timestamp of the assistant message")
    answer_id: str | None = Field(None, description="Unique ID of the assistant's answer message")
    rating: int = Field(..., ge=1, le=5, description="1=thumbs down, 5=thumbs up")
    comment: str | None = Field(None, description="Optional user feedback comment")

def save_feedback_locally(feedback_doc):
    """Append feedback to a daily JSON file in the local feedback directory."""
    try:
        date_str = datetime.utcnow().strftime("%Y-%m-%d")
        daily_file = os.path.join(LOCAL_FEEDBACK_DIR, f"feedback_{date_str}.json")

        if os.path.exists(daily_file):
            with open(daily_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        else:
            data = []

        data.append(feedback_doc)

        with open(daily_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)

    except Exception as e:
        print(f"[Warning] Failed to save feedback locally: {e}")


def save_feedback_to_directory(feedback_doc):
    """
    Save feedback in nested folder structure:
    feedback_dir/YYYY/DDMMYYYY/DDMMYYYY_HHMMSS.json
    """
    try:
        base_dir = "feedback"  # main feedback directory
        now = datetime.utcnow()

        year_dir = os.path.join(base_dir, str(now.year))
        day_folder = now.strftime("%d%m%Y")
        day_dir = os.path.join(year_dir, day_folder)

        # ensure directories exist
        os.makedirs(day_dir, exist_ok=True)

        # create file name like ddmmyyyy_hhmmss.json
        file_name = f"{day_folder}_{now.strftime('%H%M%S')}.json"
        file_path = os.path.join(day_dir, file_name)

        # write feedback data
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(feedback_doc, f, indent=4, ensure_ascii=False)

        print(f"[Info] Feedback saved at: {file_path}")
        return file_path

    except Exception as e:
        print(f"[Error] Failed to save feedback to directory: {e}")
        return None




@router.post("/")
async def save_feedback(feedback: Feedback):
    try:
        feedback_id = str(uuid.uuid4())
        feedback_doc = feedback.dict()
        feedback_doc["id"] = feedback_id
        feedback_doc["timestamp"] = datetime.utcnow().isoformat()

        # Store in Elasticsearch
        es.index(index=INDEX, id=feedback_id, document=feedback_doc)

        # Store feedback in daily JSON file (optional legacy)
        save_feedback_locally(feedback_doc)

        # Store feedback in directory structure
        file_path = save_feedback_to_directory(feedback_doc)

        return {
            "success": True,
            "message": "Feedback recorded successfully",
            "feedback_id": feedback_id,
            "file_path": file_path
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save feedback: {str(e)}")