from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import shutil
import uuid
from pathlib import Path
from datetime import datetime

from app.config import settings
from app.services.rag_engine_v2 import enhanced_rag_engine as rag_engine
from app.services.elasticsearch_service import es_service
from app.services.ollama_service import ollama_service
from app.api.ollama_routes import router as ollama_router
import logging


logging.basicConfig(
    level=settings.LOG_LEVEL,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# -----------------------
# FastAPI App
# -----------------------
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Machine Assisted Natural Text Reasoning and Analysis"
)

# -----------------------
# Include Routers
# -----------------------
from app.api import feedback
from app.api import conversations

app.include_router(ollama_router, prefix="/api/ollama", tags=["ollama"])
app.include_router(feedback.router)
app.include_router(conversations.router)

# -----------------------
# CORS Middleware
# -----------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)





from pydantic import ConfigDict

# ==================== NEW SESSION MODELS ====================

class SessionState(BaseModel):
    user_id: str
    conversations: dict
    current_conversation_id: str
    show_file_upload: bool = False
    show_doc_manager: bool = False
    last_updated: str

class SaveSessionRequest(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    
    user_id: str
    session_state: dict












# ==================== SESSION ENDPOINTS ====================

@app.post("/api/session/save")
async def save_session(request: SaveSessionRequest):
    """Save user session state to Elasticsearch"""
    try:
        es = es_service.client
        
        # Create session document
        session_doc = {
            "user_id": request.user_id,
            "session_state": request.session_state,
            "last_updated": datetime.utcnow().isoformat(),
            "timestamp": datetime.utcnow().isoformat()
        }
        
        # Index with user_id as document ID (overwrite existing)
        es.index(
            index="user_sessions",
            id=request.user_id,
            document=session_doc,
            refresh=True
        )
        
        logger.info(f"✅ Session saved for user: {request.user_id}")
        return {"success": True, "message": "Session saved successfully"}
        
    except Exception as e:
        logger.error(f"❌ Failed to save session: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/session/{user_id}")
async def get_session(user_id: str):
    """Retrieve user session state from Elasticsearch"""
    try:
        es = es_service.client
        
        # Try to get session document
        try:
            result = es.get(index="user_sessions", id=user_id)
            session_data = result["_source"]
            
            logger.info(f"✅ Session retrieved for user: {user_id}")
            return {
                "success": True,
                "session_state": session_data.get("session_state"),
                "last_updated": session_data.get("last_updated")
            }
        except Exception as e:
            # Session doesn't exist yet
            logger.info(f"ℹ️ No existing session for user: {user_id}")
            return {
                "success": True,
                "session_state": None,
                "message": "No existing session found"
            }
            
    except Exception as e:
        logger.error(f"❌ Failed to retrieve session: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/session/{user_id}")
async def delete_session(user_id: str):
    """Delete user session"""
    try:
        es = es_service.client
        es.delete(index="user_sessions", id=user_id)
        
        logger.info(f"✅ Session deleted for user: {user_id}")
        return {"success": True, "message": "Session deleted successfully"}
        
    except Exception as e:
        logger.error(f"❌ Failed to delete session: {e}")
        return {"success": False, "error": str(e)}





# -----------------------
# Request/Response Models
# -----------------------
class QueryRequest(BaseModel):
    question: str
    top_k: Optional[int] = 5

class QueryResponse(BaseModel):
    answer: str
    sources: list
    chunks_used: int

# -----------------------
# Health & Root Endpoints
# -----------------------
@app.get("/")
async def root():
    return {
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running"
    }

@app.get("/health")
async def health_check():
    """System health check"""
    es_healthy = es_service.client.ping()
    ollama_healthy = ollama_service.health_check()
    
    return {
        "status": "healthy" if (es_healthy and ollama_healthy) else "degraded",
        "elasticsearch": "connected" if es_healthy else "disconnected",
        "ollama": "connected" if ollama_healthy else "disconnected"
    }







@app.post("/api/documents/upload")
async def upload_document(file: UploadFile = File(...)):
    """Upload and process a document"""
    
    allowed_extensions = ['.pdf', '.docx', '.txt']
    file_ext = Path(file.filename).suffix.lower()
    
    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type. Allowed: {allowed_extensions}"
        )
    
    # Validate file size
    file.file.seek(0, 2)
    file_size = file.file.tell()
    file.file.seek(0)
    
    if file_size > settings.MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"File too large. Max size: {settings.MAX_FILE_SIZE} bytes"
        )
    
    temp_file = Path(settings.UPLOAD_DIR) / f"{uuid.uuid4()}_{file.filename}"
    document_id = str(uuid.uuid4())  # Unique document ID

    try:
        with temp_file.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        # Index metadata in Elasticsearch before processing
        from app.services.elasticsearch_service import es_service
        es = es_service.client

        try:
            es_service.index_document_metadata({
                "document_id": document_id,
                "filename": file.filename,
                "uploaded_at": datetime.utcnow().isoformat(),
                "size": file_size,
            })

            
            logger.info(f"✅ Document metadata indexed for {file.filename}")
        except Exception as e:
            logger.warning(f"⚠️ Failed to index document metadata: {e}")

        # Process document (chunk + embed)
        result = rag_engine.ingest_document(str(temp_file), file.filename)

        # Delete temporary file after ingestion
        temp_file.unlink()

        if result['success']:
            # Add document_id to result so frontend can use it
            result['document_id'] = document_id
            return result
        else:
            raise HTTPException(status_code=500, detail=result.get('error'))
            
    except Exception as e:
        if temp_file.exists():
            temp_file.unlink()
        raise HTTPException(status_code=500, detail=str(e))
    
@app.get("/api/documents")
async def list_documents():
    """List all indexed documents"""
    documents = rag_engine.list_documents()
    return {"documents": documents}

@app.delete("/api/documents/{document_id}")
async def delete_document(document_id: str):
    """Delete a document"""
    result = rag_engine.delete_document(document_id)
    if result['success']:
        return result
    else:
        raise HTTPException(status_code=500, detail=result.get('error'))
    
@app.delete("/api/documents")
async def delete_all_documents():
    """Delete all documents"""
    try:
        result = rag_engine.delete_all_documents()
        if result.get("success", False):
            return result
        else:
            raise HTTPException(status_code=500, detail=result.get("error", "Failed to delete all documents"))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# -----------------------
# Query Endpoint
# -----------------------
@app.post("/api/query", response_model=QueryResponse)
async def query_documents(request: QueryRequest):
    """Query the document knowledge base"""

    if not request.question or len(request.question.strip()) == 0:
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    # 🔒 HARD BLOCK: No documents uploaded
    documents = rag_engine.list_documents()
    if not documents or len(documents) == 0:
        raise HTTPException(
            status_code=400,
            detail="No documents uploaded. Please upload a document to proceed."
        )

    # result = rag_engine.query(request.question, request.top_k)
    result = rag_engine.hybrid_query(request.question, request.top_k)


    # Optional: Extra safety check
    if result.get("chunks_used", 0) == 0:
        raise HTTPException(
            status_code=400,
            detail="No relevant context found in uploaded documents."
        )

    return result

# -----------------------
# Main
# -----------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
