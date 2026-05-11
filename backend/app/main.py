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
from app.services.graph_service import graph_service
from app.services.graph_schema import GraphSchema

GraphSchema.setup()

import logging


logging.basicConfig(
    level=settings.LOG_LEVEL,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ====================
# Table Question Router
# ====================

TABLE_KEYWORDS = [
    "table", "row", "column", "how many", "count",
    "total", "sum", "average", "maximum", "minimum",
    "reported", "number of"
]

def is_table_question(question: str) -> bool:
    q = question.lower()
    return any(k in q for k in TABLE_KEYWORDS)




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
        logger.info(f"🚀 Starting ingestion for {file.filename} (doc_id={document_id})")

        result = rag_engine.ingest_document(str(temp_file), file.filename, document_id=document_id )

        from app.services.graph_service import graph_service

        graph_service.create_document_node(
            doc_id=document_id,
            filename=file.filename
        )

        logger.info(f"📨 Ingestion result: {result}")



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

    result = rag_engine.query(request.question, request.top_k)
    # result = rag_engine.query(
    #     question=request.question,
    #     session_id=request.session_id,
    #     document_filter=request.document_id
    # )

 
    # Optional: Extra safety check
    if result.get("chunks_used", 0) == 0:
        raise HTTPException(
            status_code=400,
            detail="No relevant context found in uploaded documents."
        )

    return result






# -----------------------
# Hybrid Query Endpoint (Vector + Graph)
# -----------------------
class HybridQueryRequest(BaseModel):
    question: str
    top_k: Optional[int] = 5
    graph_depth: Optional[int] = 2
    session_id: Optional[str] = None

class HybridQueryResponse(BaseModel):
    answer: str
    sources: list
    graph_context: str
    chunks_used: int
    entities_found: list
    mode: str

@app.post("/api/query/hybrid", response_model=HybridQueryResponse)
async def hybrid_query_documents(request: HybridQueryRequest):
    """
    Query using both vector similarity and knowledge graph.
    Provides richer, more contextual answers.
    """
    if not request.question or len(request.question.strip()) == 0:
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    # Check documents
    documents = rag_engine.list_documents()
    if not documents or len(documents) == 0:
        raise HTTPException(
            status_code=400,
            detail="No documents uploaded. Please upload a document to proceed."
        )

    result = rag_engine.hybrid_query(
        question=request.question,
        session_id=request.session_id,
        top_k=request.top_k,
        graph_depth=request.graph_depth
    )

    return result


# -----------------------
# Graph Query Endpoints
# -----------------------
@app.get("/api/graph/entities")
async def get_graph_entities():
    """Get all entities in the knowledge graph"""
    try:
        query = """
        MATCH (e:Entity)
        RETURN e.name AS name, COUNT{(e)-[:RELATIONSHIP]-()} AS connections
        ORDER BY connections DESC
        LIMIT 100
        """
        results = graph_service._run(query)
        return {"entities": results, "count": len(results)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/graph/relations/{entity_name}")
async def get_entity_relations(entity_name: str):
    """Get all relations for a specific entity"""
    try:
        query = """
        MATCH (e:Entity {name: $name})-[r:RELATIONSHIP]-(n)
        RETURN e.name AS source, r.type AS relation, n.name AS target
        LIMIT 50
        """
        results = graph_service._run(query, {"name": entity_name})
        return {"entity": entity_name, "relations": results, "count": len(results)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/graph/document/{document_id}")
async def get_document_graph(document_id: str):
    """Get knowledge graph for a specific document"""
    try:
        query = """
        MATCH (d:Document {id: $doc_id})-[:CONTAINS]->(e:Entity)-[r:RELATIONSHIP]-(n)
        RETURN d.filename AS document, 
               e.name AS source, 
               r.type AS relation, 
               n.name AS target
        LIMIT 100
        """
        results = graph_service._run(query, {"doc_id": document_id})
        return {
            "document_id": document_id, 
            "graph": results, 
            "triple_count": len(results)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))




@app.get("/api/graph/data")
async def get_graph_data(limit: int = 100):
    try:
        query = """
        MATCH (h:Entity)-[r:RELATIONSHIP]->(t:Entity)
        RETURN
            id(h) AS source_id,
            h.name AS source,
            r.type AS relation,
            id(t) AS target_id,
            t.name AS target
        LIMIT $limit
        """
        records = graph_service._run(query, {"limit": limit})

        nodes = {}
        edges = []

        for row in records:
            nodes[row["source_id"]] = {
                "id": row["source_id"],
                "label": row["source"]
            }
            nodes[row["target_id"]] = {
                "id": row["target_id"],
                "label": row["target"]
            }
            edges.append({
                "source": row["source_id"],
                "target": row["target_id"],
                "label": row["relation"]
            })

        return {
            "nodes": list(nodes.values()),
            "edges": edges
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))




@app.get("/api/graph/stats")
async def get_graph_stats():
    try:
        stats_query = """
        CALL {
            MATCH (e:Entity)
            RETURN COUNT(e) AS entities
        }
        CALL {
            MATCH (d:Document)
            RETURN COUNT(d) AS documents
        }
        CALL {
            MATCH ()-[r:RELATIONSHIP]->()
            RETURN COUNT(r) AS relations
        }
        RETURN entities, documents, relations
        """
        result = graph_service._run(stats_query)
        return result[0] if result else {
            "entities": 0,
            "documents": 0,
            "relations": 0
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))




# -----------------------
# Main
# -----------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
