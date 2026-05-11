from typing import Dict, List, Optional
from datetime import datetime
import uuid
import shutil
from pathlib import Path
from collections import deque
import re

from app.config import settings
from app.utils.document_loader import document_loader
from app.utils.chunking import chunking_service
from app.utils.embeddings import embedding_service
from app.services.elasticsearch_service import es_service
from app.services.ollama_service import ollama_service
from app.services.graph_service import graph_service

import logging
logger = logging.getLogger(__name__)


class ConversationMemory:
    """Manages conversation history for context-aware responses"""
    def __init__(self, max_history=10):
        self.conversations = {}
        self.max_history = max_history
    
    def add_turn(self, session_id, question, answer):
        if session_id not in self.conversations:
            self.conversations[session_id] = deque(maxlen=self.max_history)

        self.conversations[session_id].append({
            "question": question,
            "answer": answer,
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
    """RAG engine with Neo4j Knowledge Graph integration"""
    
    def __init__(self):
        self.upload_dir = Path(settings.UPLOAD_DIR)
        self.document_dir = Path(settings.DOCUMENT_DIR)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.document_dir.mkdir(parents=True, exist_ok=True)
        self.memory = ConversationMemory()
        
        # Graph extraction settings
        self.enable_graph = True  # Toggle for graph extraction
        self.min_entity_length = 3  # Minimum characters for entity
    
    # ========================= GRAPH EXTRACTION =========================
    
    def _extract_entities_and_relations(self, text: str) -> List[tuple]:
        """
        Extract (head, relation, tail) triples using LLM.
        Enhanced prompt optimized for Llama 3.1.
        """
        # Skip very short chunks
        if len(text.strip()) < 50:
            return []
        
        # Use specialized extraction method if available
        if hasattr(ollama_service, 'generate_structured_extraction'):
            response = ollama_service.generate_structured_extraction(text[:1500])
        else:
            # Fallback to regular generate with optimized prompt
            prompt = f"""Extract relationships from this text. Output format: ENTITY1 | RELATIONSHIP | ENTITY2

Example:
Apple | founded_by | Steve Jobs
Paris | capital_of | France

Text: {text[:1500]}

Relationships:"""
            response = ollama_service.generate(prompt)
        
        logger.debug(f"LLM extraction response: {response[:200]}...")
        
        # Check for no results
        if not response or "NONE" in response.upper() or len(response.strip()) < 5:
            return []
        
        triples = []
        for line in response.split("\n"):
            line = line.strip()
            
            # Skip empty lines, explanatory text, or markdown
            if not line or line.startswith('#') or line.startswith('-') or line.startswith('*'):
                continue
            
            # Remove common prefixes
            for prefix in ['- ', '* ', '• ', '→ ', '> ']:
                if line.startswith(prefix):
                    line = line[len(prefix):].strip()
            
            # Look for pipe-separated format
            if "|" in line:
                parts = [p.strip() for p in line.split("|")]
                
                # Should have exactly 3 parts
                if len(parts) == 3:
                    head, rel, tail = parts
                    
                    # Clean up any quotes or extra formatting
                    head = head.strip('"\'()[]{}')
                    tail = tail.strip('"\'()[]{}')
                    rel = rel.strip('"\'()[]{}')
                    
                    # Filter out very short or generic entities
                    if (len(head) >= self.min_entity_length and 
                        len(tail) >= self.min_entity_length and
                        len(rel) >= 2 and
                        head.lower() not in ['it', 'this', 'that', 'they', 'the', 'a', 'an'] and
                        tail.lower() not in ['it', 'this', 'that', 'they', 'the', 'a', 'an']):
                        
                        # Clean and normalize
                        head = self._normalize_entity(head)
                        tail = self._normalize_entity(tail)
                        rel = self._normalize_relation(rel)
                        
                        triples.append((head, rel, tail))
                        logger.debug(f"  ✓ Triple: {head} -[{rel}]-> {tail}")
        
        logger.info(f"Extracted {len(triples)} triples from chunk")
        return triples
    
    def _normalize_entity(self, entity: str) -> str:
        """Normalize entity names for consistency"""
        # Remove extra whitespace
        entity = " ".join(entity.split())
        # Capitalize properly (title case for names)
        entity = entity.title()
        return entity
    
    def _normalize_relation(self, relation: str) -> str:
        """Normalize relation names"""
        # Convert to lowercase and replace spaces with underscores
        relation = relation.lower().strip()
        relation = re.sub(r'\s+', '_', relation)
        return relation

    def _looks_like_table(self, text: str) -> bool:
        lines = text.split("\n")
        if len(lines) < 5:
            return False
        
        digit_lines = sum(
            1 for l in lines
            if sum(c.isdigit() for c in l) > len(l) * 0.3
        )
        return digit_lines / len(lines) > 0.4
    
    def _simple_entity_extraction(self, text: str) -> List[tuple]:
        """
        Fallback: Simple rule-based entity extraction.
        Looks for patterns like "X is Y", "X works at Y", etc.
        """
        triples = []
        
        # Common relationship patterns
        patterns = [
            (r'(\w+(?:\s+\w+){0,2})\s+(?:is|was)\s+(?:a|an|the)\s+(\w+(?:\s+\w+){0,2})', 'is_a'),
            (r'(\w+(?:\s+\w+){0,2})\s+(?:works|worked)\s+(?:at|for)\s+(\w+(?:\s+\w+){0,2})', 'works_at'),
            (r'(\w+(?:\s+\w+){0,2})\s+(?:located|based)\s+in\s+(\w+(?:\s+\w+){0,2})', 'located_in'),
            (r'(\w+(?:\s+\w+){0,2})\s+(?:founded|created|established)\s+(\w+(?:\s+\w+){0,2})', 'founded'),
        ]
        
        for pattern, rel_type in patterns:
            matches = re.findall(pattern, text, re.IGNORECASE)
            for match in matches:
                if len(match) == 2:
                    head, tail = match
                    head = self._normalize_entity(head)
                    tail = self._normalize_entity(tail)
                    if head and tail and len(head) > 2 and len(tail) > 2:
                        triples.append((head, rel_type, tail))
        
        return triples
    
    def _build_graph_from_chunks(self, doc_id: str, filename: str, chunks: List[Dict]):
        """
        Build knowledge graph from document chunks.
        Enhanced with better error handling and batch processing.
        """
        if not self.enable_graph:
            logger.info("Graph extraction disabled")
            return
        
        try:
            # Create document node
            graph_service.create_document_node(doc_id, filename)
            logger.info(f"✅ Created Document node for {filename}")
            
            total_triples = 0
            failed_chunks = 0
            llm_triples = 0
            rule_triples = 0
            
            # Process chunks (limit to avoid excessive processing time)
            max_chunks = min(len(chunks), 50)  # Process first 50 chunks max
            
            for idx in range(max_chunks):
                chunk = chunks[idx]
                if self._looks_like_table(chunk["text"]):
                    logger.debug("Skipping tabular/statistical chunk for graph")
                    continue
                try:
                    # Try LLM extraction first
                    triples = self._extract_entities_and_relations(chunk["text"])
                    
                    # Fallback to rule-based if LLM returns nothing
                    if not triples:
                        logger.debug(f"LLM found 0 triples, trying rule-based extraction...")
                        triples = self._simple_entity_extraction(chunk["text"])
                        if triples:
                            rule_triples += len(triples)
                            logger.debug(f"  Rule-based found {len(triples)} triples")
                    else:
                        llm_triples += len(triples)
                    
                    if triples:
                        # Add each triple to graph
                        for head, relation, tail in triples:
                            try:
                                graph_service.add_entity_relation(
                                    doc_id=doc_id,
                                    head=head,
                                    relation=relation,
                                    tail=tail
                                )
                                total_triples += 1
                            except Exception as rel_error:
                                logger.warning(f"Failed to add relation {head}-{relation}->{tail}: {rel_error}")
                    else:
                        # Log chunk preview when no triples found
                        if idx < 3:  # Only log first 3 for debugging
                            logger.debug(f"No triples from chunk {idx}: {chunk['text'][:150]}...")
                    
                    # Log progress every 10 chunks
                    if (idx + 1) % 10 == 0:
                        logger.info(f"Processed {idx + 1}/{max_chunks} chunks, {total_triples} triples added (LLM: {llm_triples}, Rules: {rule_triples})")
                        
                except Exception as chunk_error:
                    failed_chunks += 1
                    logger.warning(f"Failed to process chunk {idx}: {chunk_error}")
            
            logger.info(f"✅ Graph building complete for {filename}")
            logger.info(f"   Total triples: {total_triples} (LLM: {llm_triples}, Rule-based: {rule_triples})")
            logger.info(f"   Processed chunks: {max_chunks}/{len(chunks)}")
            logger.info(f"   Failed chunks: {failed_chunks}/{max_chunks}")
            
        except Exception as e:
            logger.error(f"❌ Graph building failed for {filename}: {e}")
    
    # ========================= DOCUMENT INGESTION =========================
    
    def ingest_document(self, file_path: str, original_filename: str, 
                       document_id: Optional[str] = None) -> Dict:
        """
        Complete document ingestion pipeline with vector + graph indexing
        """
        if document_id is None:
            document_id = str(uuid.uuid4())
        
        try:
            logger.info(f"🚀 Starting ingestion for {original_filename} (doc_id={document_id})")
            
            # 1. Load document
            doc_data = document_loader.load_document(file_path)

            if "text" in doc_data:
                text = doc_data["text"]

            elif "blocks" in doc_data:
                text = "\n".join(
                    block.get("content", "") for block in doc_data["blocks"]
                )

            elif "content" in doc_data:
                text = doc_data["content"]

            elif "full_text" in doc_data:
                text = doc_data["full_text"]

            else:
                raise ValueError(
                    f"Document loader returned no usable text. Keys: {list(doc_data.keys())}"
                )

            if not text:
                raise ValueError(
                    f"Document loader returned no text content. Keys: {list(doc_data.keys())}"
                )

            metadata = {
                "document_id": document_id,
                "filename": original_filename,
                "file_type": doc_data.get("extension", "unknown"),
                "upload_date": datetime.utcnow().isoformat(),
                "total_length": len(text),
                "full_text": text[:5000]
            }
            
     
            
            # 2. Chunk document
            logger.info(f"📄 Chunking document...")
            chunks = chunking_service.chunk_text(text, metadata)
            logger.info(f"   Created {len(chunks)} chunks")
            
            # 3. Index in Elasticsearch (Vector Store)
            logger.info(f"📊 Indexing in Elasticsearch...")
            indexed_count = 0
            for chunk in chunks:
                embedding = embedding_service.embed_text(chunk['text'])
                es_doc = {
                    "text": chunk['text'],
                    "embedding": embedding,
                    "document_id": document_id,
                    "chunk_id": chunk['chunk_id'],
                    "filename": original_filename,
                    "file_type": doc_data['extension'],
                    "upload_date": metadata['upload_date'],
                    "metadata": chunk['metadata']
                }
                es_service.index_chunk(es_doc)
                indexed_count += 1
            logger.info(f"   ✅ Indexed {indexed_count} chunks")
            
            # 4. Build Knowledge Graph
            logger.info(f"🕸️ Building knowledge graph...")
            self._build_graph_from_chunks(
                doc_id=document_id,
                filename=original_filename,
                chunks=chunks
            )
            
            # 5. Copy file to storage
            dest_path = self.document_dir / f"{document_id}_{original_filename}"
            shutil.copy(file_path, dest_path)
            
            return {
                "success": True,
                "document_id": document_id,
                "filename": original_filename,
                "chunks_indexed": indexed_count,
                "graph_enabled": self.enable_graph,
                "message": "Document processed into vector + graph stores"
            }
            
        except Exception as e:
            logger.exception(f"❌ Document ingestion failed for {original_filename}")
            return {"success": False, "error": str(e)}
    
    # ========================= QUERY METHODS =========================
    
    def _is_followup_question(self, question: str, history: List[Dict]) -> bool:
        """Detect if question is a follow-up"""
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
        """Expand follow-up questions with context"""
        if not history:
            return question
        last_turn = history[-1]
        expanded = f"Previous question was: '{last_turn['question']}'. Now the user asks: '{question}'"
        return expanded
    
    def query(self, question: str, session_id: Optional[str] = None,
              top_k: int = 8, document_filter: Optional[str] = None,
              use_graph: bool = True) -> Dict:
        """
        Standard RAG query (vector-based retrieval)
        """
        try:
            if not session_id:
                session_id = str(uuid.uuid4())
            
            logger.info(f"Processing query: {question}")
            
            # Get conversation history
            history = self.memory.get_history(session_id)
            is_followup = self._is_followup_question(question, history)
            
            # Expand follow-up questions
            search_query = question
            if is_followup:
                search_query = self._expand_followup_question(question, history)
            
            # Vector search in Elasticsearch
            query_embedding = embedding_service.embed_text(search_query)
            search_results = es_service.search_documents(
                query_text=search_query,
                query_embedding=query_embedding,
                k=top_k,
                document_filter=document_filter
            )
            
            # Prepare contexts
            contexts = [result['text'] for result in search_results] if search_results else []
            # conversation_context = self.memory.get_recent_context(session_id, num_turns=3)


            raw_history = self.memory.get_history(session_id)[-3:]
            conversation_context = [
                {"user": t["question"], "assistant": t["answer"]}
                for t in raw_history
            ]
            
            # Generate answer
            logger.info(f"Generating answer (with {len(contexts)} context chunks)")
            answer = ollama_service.generate_conversational_answer(
                contexts=contexts,
                question=question,
                conversation_history=conversation_context
            )
            
            # Prepare sources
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
            
            # Save to memory
            self.memory.add_turn(session_id, question, answer)
            
            return {
                "answer": answer,
                "sources": sources,
                "chunks_used": len(contexts),
                "session_id": session_id,
                "is_followup": is_followup,
                "conversation_turns": len(history) + 1,
                "mode": "vector_rag"
            }
            
        except Exception as e:
            logger.error(f"Error processing query: {str(e)}")
            return {
                "answer": f"I encountered an error: {str(e)}",
                "sources": [],
                "chunks_used": 0,
                "session_id": session_id
            }
    
    def hybrid_query(self, question: str, session_id: Optional[str] = None,
                    top_k: int = 5, graph_depth: int = 2) -> Dict:
        """
        Hybrid query combining vector RAG + knowledge graph
        """
        try:
            if not session_id:
                session_id = str(uuid.uuid4())
            
            logger.info(f"🔄 Hybrid query: {question}")
            
            # 1. Vector RAG retrieval
            query_embedding = embedding_service.embed_text(question)
            search_results = es_service.search_documents(
                query_text=question,
                query_embedding=query_embedding,
                k=top_k
            )
            vector_contexts = [r["text"] for r in search_results]
            
            # 2. Extract entities from question
            question_entities = self._extract_entities_from_query(question)
            logger.info(f"   Extracted entities: {question_entities}")
            
            # 3. Get graph context
            graph_context = self._get_graph_context(
                entities=question_entities,
                depth=graph_depth
            )
            
            # 4. Combine contexts
            combined_context = self._merge_contexts(vector_contexts, graph_context)
            
            # 5. Generate answer with both sources
            # conversation_history = self.memory.get_recent_context(session_id)
            raw_history = self.memory.get_history(session_id)[-3:]
            conversation_history = [
                {"user": t["question"], "assistant": t["answer"]}
                for t in raw_history
            ]



            answer = ollama_service.generate_conversational_answer(
                contexts=[combined_context],
                question=question,
                conversation_history=conversation_history
            )

            sources = []
            for r in search_results[:5]:
                if isinstance(r, dict):
                    sources.append({
                        "filename": r.get("filename"),
                        "text_preview": r.get("text", "")[:300] + "...",
                        "score": r.get("score")
                    })
                else:  # fallback if it's already just text
                    sources.append({
                        "filename": None,
                        "text_preview": str(r)[:300] + "...",
                        "score": None
                    })
            
            # Save to memory
            self.memory.add_turn(session_id, question, answer)

            
            return {
                "answer": answer,
                "sources": sources,
                "graph_context": graph_context if graph_context else "No graph data",
                "chunks_used": len(vector_contexts),
                "entities_found": question_entities,
                "session_id": session_id,
                "mode": "hybrid_rag"
            }
            
        except Exception as e:
            logger.error(f"Error in hybrid query: {e}")
            # Fallback to regular query
            return self.query(question, session_id, top_k, use_graph=False)
    
    def _extract_entities_from_query(self, question: str) -> List[str]:
        """Extract potential entities from user question"""
        # Simple approach: look for capitalized words and noun phrases
        # You can enhance this with NER or LLM-based extraction
        words = question.split()
        entities = []
        
        for word in words:
            # Capitalize words (potential entity names)
            if len(word) > 3 and word[0].isupper():
                entities.append(word)
        
        # Also try LLM extraction for better results
        try:
            prompt = f"Extract only the key entities (names, places, concepts) from this question. Return them comma-separated:\n{question}\n\nEntities:"
            response = ollama_service.generate(prompt)
            llm_entities = [e.strip() for e in response.split(',') if len(e.strip()) > 2]
            entities.extend(llm_entities)
        except:
            pass
        
        return list(set(entities))  # Remove duplicates
    
    def _get_graph_context(self, entities: List[str], depth: int = 2) -> str:
        """
        Retrieve graph neighborhood for given entities
        """
        if not entities:
            return ""
        
        try:
            query = """
            MATCH path = (e:Entity)-[r:RELATIONSHIP*1..2]-(n)
            WHERE e.name IN $entities
            RETURN e.name AS source, 
                   [rel in relationships(path) | rel.type][0] AS relation,
                   n.name AS target
            LIMIT 50
            """
            
            rows = graph_service._run(query, {"entities": entities})
            
            if not rows:
                return ""
            
            # Format as readable text
            facts = []
            for row in rows:
                source = row.get('source', '')
                relation = row.get('relation', '')
                target = row.get('target', '')
                if source and relation and target:
                    facts.append(f"{source} {relation} {target}")
            
            return "\n".join(facts) if facts else ""
            
        except Exception as e:
            logger.error(f"Error getting graph context: {e}")
            return ""
    
    def _merge_contexts(self, vector_contexts: List[str], graph_context: str) -> str:
        """Merge vector and graph contexts into unified context"""
        merged = ""
        
        if graph_context:
            merged += "=== Knowledge Graph Facts ===\n"
            merged += graph_context
            merged += "\n\n"
        
        if vector_contexts:
            merged += "=== Retrieved Document Chunks ===\n"
            merged += "\n\n".join(vector_contexts)
        
        return merged
    
    # ========================= DOCUMENT MANAGEMENT =========================
    
    def summarize_document(self, document_id: str) -> Dict:
        """Summarize a document"""
        try:
            all_chunks = es_service.get_document_chunks(document_id)
            if not all_chunks:
                return {"success": False, "error": "Document not found"}
            
            # Sample chunks if too many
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
    
    def clear_conversation(self, session_id: str) -> Dict:
        """Clear conversation history"""
        self.memory.clear_session(session_id)
        return {"success": True, "message": "Conversation cleared"}
    
    def delete_document(self, document_id: str) -> Dict:
        """Delete document from both Elasticsearch and Neo4j"""
        try:
            # Delete from Elasticsearch
            es_service.delete_document(document_id)
            
            # Delete from Neo4j graph
            try:
                graph_service.delete_document_subgraph(document_id)
                logger.info(f"✅ Deleted graph data for document {document_id}")
            except Exception as graph_error:
                logger.warning(f"Failed to delete graph data: {graph_error}")
            
            # Delete from filesystem
            deleted_files = []
            for file_path in self.document_dir.glob(f"{document_id}_*"):
                try:
                    file_path.unlink()
                    deleted_files.append(file_path.name)
                    logger.info(f"Deleted file: {file_path}")
                except Exception as e:
                    logger.warning(f"Could not delete file {file_path}: {e}")
            
            return {
                "success": True,
                "message": f"Document deleted from all stores. {len(deleted_files)} file(s) removed.",
                "deleted_files": deleted_files
            }
            
        except Exception as e:
            logger.error(f"Error deleting document {document_id}: {str(e)}")
            return {"success": False, "error": str(e)}
    
    def delete_all_documents(self) -> Dict:
        """Delete all documents from all stores"""
        try:
            # Delete from Elasticsearch
            es_result = es_service.delete_all_documents()
            
            # Delete all from Neo4j
            try:
                query = "MATCH (n) DETACH DELETE n"
                graph_service._run(query)
                logger.info("✅ Deleted all graph data")
            except Exception as graph_error:
                logger.warning(f"Failed to delete all graph data: {graph_error}")
            
            # Remove local files
            deleted_files = []
            for file_path in self.document_dir.glob("*"):
                try:
                    file_path.unlink()
                    deleted_files.append(file_path.name)
                except Exception as e:
                    logger.warning(f"Could not delete file {file_path}: {e}")
            
            return {
                "success": True,
                "message": f"All documents deleted. {len(deleted_files)} file(s) removed.",
                "deleted_files": deleted_files,
                "es_result": es_result
            }
            
        except Exception as e:
            logger.error(f"Error deleting all documents: {e}")
            return {"success": False, "error": str(e)}
    
    def list_documents(self) -> List[Dict]:
        """List all indexed documents"""
        try:
            return es_service.get_all_documents()
        except Exception as e:
            logger.error(f"Error listing documents: {str(e)}")
            return []


# Singleton instance
enhanced_rag_engine = EnhancedRAGEngine()