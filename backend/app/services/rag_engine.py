from typing import Dict, List, Optional
from datetime import datetime
import uuid
import shutil
from pathlib import Path
from collections import deque

from app.config import settings
from app.utils.document_loader import document_loader
from app.utils.chunking import chunking_service
from app.utils.embeddings import embedding_service
from app.services.elasticsearch_service import es_service
from app.services.ollama_service import ollama_service

import logging
logger = logging.getLogger(__name__)


class ConversationMemory:
    """Manages conversation history for context-aware responses"""
    def __init__(self, max_history=10):
        self.conversations = {}
        self.max_history = max_history
    
    def add_turn(self, session_id: str, question: str, answer: str, sources: List[Dict]):
        if session_id not in self.conversations:
            self.conversations[session_id] = deque(maxlen=self.max_history)
        self.conversations[session_id].append({
            "question": question,
            "answer": answer,
            "sources": sources,
            "timestamp": datetime.utcnow().isoformat()
        })
    
    def get_history(self, session_id: str) -> List[Dict]:
        return list(self.conversations.get(session_id, []))
    
    def get_recent_context(self, session_id: str, num_turns: int = 3) -> str:
        history = self.get_history(session_id)
        if not history:
            return ""
        recent = history[-num_turns:]
        context_parts = []
        for turn in recent:
            context_parts.append(f"User: {turn['question']}")
            context_parts.append(f"Assistant: {turn['answer']}")
        return "\n".join(context_parts)
    
    def clear_session(self, session_id: str):
        if session_id in self.conversations:
            del self.conversations[session_id]


class EnhancedRAGEngine:
    """RAG engine with document ingestion, ChatGPT-style Q&A, summarization"""
    def __init__(self):
        self.upload_dir = Path(settings.UPLOAD_DIR)
        self.document_dir = Path(settings.DOCUMENT_DIR)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.document_dir.mkdir(parents=True, exist_ok=True)
        self.memory = ConversationMemory()
    
    # ------------------------- NEW: reset document store -------------------------
    def reset_document_store(self):
        """Clear all existing documents from Elasticsearch / vector store"""
        try:
            all_docs = es_service.get_all_documents()
            for doc in all_docs:
                es_service.delete_document(doc['document_id'])
            logger.info("All previous documents cleared from the store.")
        except Exception as e:
            logger.error(f"Error resetting document store: {e}")
    
    # ------------------------- Ingest PDF / document -------------------------
    
    def ingest_document(self, file_path: str, original_filename: str) -> Dict:
        """Complete document ingestion pipeline"""
        try:
            # ⚡ Delete old version of same file (if exists)
            es_service.delete_all_documents()
            logger.info("Cleared all old documents before indexing the new one.")

            
            doc_id = str(uuid.uuid4())
            logger.info(f"Loading document: {original_filename}")

            doc_data = document_loader.load_document(file_path)
            
            metadata = {
                "document_id": doc_id,
                "filename": original_filename,
                "file_type": doc_data['extension'],
                "upload_date": datetime.utcnow().isoformat(),
                "total_length": len(doc_data['text']),
                "full_text": doc_data['text'][:5000]  # For quick access
            }
            
            logger.info(f"Chunking document...")
            chunks = chunking_service.chunk_text(doc_data['text'], metadata)
            logger.info(f"Created {len(chunks)} chunks")
            
            indexed_count = 0
            for chunk in chunks:
                embedding = embedding_service.embed_text(chunk['text'])
                es_doc = {
                    "text": chunk['text'],
                    "embedding": embedding,
                    "document_id": doc_id,
                    "chunk_id": chunk['chunk_id'],
                    "filename": original_filename,
                    "file_type": doc_data['extension'],
                    "upload_date": metadata['upload_date'],
                    "metadata": chunk['metadata']
                }
                es_service.index_chunk(es_doc)
                indexed_count += 1
            
            dest_path = self.document_dir / f"{doc_id}_{original_filename}"
            shutil.copy(file_path, dest_path)
            
            logger.info(f"Document ingested successfully: {doc_id}")
            return {
                "success": True,
                "document_id": doc_id,
                "filename": original_filename,
                "chunks_indexed": indexed_count,
                "message": "Document processed successfully"
            }
        except Exception as e:
            logger.error(f"Error ingesting document: {str(e)}")
            return {"success": False, "error": str(e)}

    
    # ------------------------- Detect follow-up questions -------------------------
    def _is_followup_question(self, question: str, history: List[Dict]) -> bool:
        if not history:
            return False
        followup_indicators = [
            "what about", "how about", "tell me more", "explain that",
            "what do you mean", "can you elaborate", "also", "additionally",
            "it", "this", "that", "they", "those", "these"
        ]
        question_lower = question.lower()
        return any(indicator in question_lower for indicator in followup_indicators)
    
    def _expand_followup_question(self, question: str, history: List[Dict]) -> str:
        if not history:
            return question
        last_turn = history[-1]
        expanded = f"Previous question was: '{last_turn['question']}'. Now the user asks: '{question}'"
        return expanded
    
    # ------------------------- Query RAG / Ollama -------------------------
    def query(self, question: str, session_id: Optional[str] = None, 
              top_k: int = 8, document_filter: Optional[str] = None) -> Dict:
        try:
            if not session_id:
                session_id = str(uuid.uuid4())
            
            logger.info(f"Processing query: {question}")
            
            history = self.memory.get_history(session_id)
            is_followup = self._is_followup_question(question, history)
            search_query = question
            if is_followup:
                search_query = self._expand_followup_question(question, history)
            
            query_embedding = embedding_service.embed_text(search_query)
            search_results = es_service.hybrid_search(
                query_text=search_query,
                query_embedding=query_embedding,
                k=top_k,
                document_filter=document_filter
            )
            
            contexts = [result['text'] for result in search_results] if search_results else []
            conversation_context = self.memory.get_recent_context(session_id, num_turns=3)
            
            logger.info(f"Generating answer (with {len(contexts)} context chunks)")
            answer = ollama_service.generate_conversational_answer(
                contexts=contexts,
                question=question,
                conversation_history=conversation_context
            )
            
            sources = []
            if search_results:
                sources = [
                    {
                        "filename": result['filename'],
                        "text_preview": result['text'][:300] + "...",
                        "score": result['score']
                    }
                    for result in search_results[:5]
                ]
            
            self.memory.add_turn(session_id, question, answer, sources)
            
            return {
                "answer": answer,
                "sources": sources,
                "chunks_used": len(contexts),
                "session_id": session_id,
                "is_followup": is_followup,
                "conversation_turns": len(history) + 1,
                "mode": "document" if contexts else "general"
            }
        except Exception as e:
            logger.error(f"Error processing query: {str(e)}")
            return {
                "answer": f"I encountered an error: {str(e)}",
                "sources": [],
                "chunks_used": 0,
                "session_id": session_id
            }
    
    # ------------------------- Summarize document -------------------------
    def summarize_document(self, document_id: str) -> Dict:
        try:
            all_chunks = es_service.get_document_chunks(document_id)
            if not all_chunks:
                return {"success": False, "error": "Document not found"}
            
            if len(all_chunks) > 20:
                step = len(all_chunks) // 20
                sampled_chunks = [all_chunks[i] for i in range(0, len(all_chunks), step)]
                combined_text = "\n\n".join([c['text'] for c in sampled_chunks])
            else:
                combined_text = "\n\n".join([c['text'] for c in all_chunks])
            
            summary = ollama_service.generate_summary(combined_text)
            
            return {
                "success": True,
                "summary": summary,
                "document_id": document_id,
                "chunks_analyzed": len(all_chunks)
            }
        except Exception as e:
            logger.error(f"Error summarizing document: {str(e)}")
            return {"success": False, "error": str(e)}
    
    # ------------------------- Conversation / Document Management -------------------------
    def clear_conversation(self, session_id: str) -> Dict:
        self.memory.clear_session(session_id)
        return {"success": True, "message": "Conversation cleared"}
    
    def delete_document(self, document_id: str) -> Dict:
        try:
            es_service.delete_document(document_id)
            return {"success": True, "message": "Document deleted"}
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def list_documents(self) -> List[Dict]:
        try:
            return es_service.get_all_documents()
        except Exception as e:
            logger.error(f"Error listing documents: {str(e)}")
            return []


enhanced_rag_engine = EnhancedRAGEngine()
