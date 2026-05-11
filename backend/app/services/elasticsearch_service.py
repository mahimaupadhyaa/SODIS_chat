from elasticsearch import Elasticsearch
from typing import List, Dict, Any
from app.config import settings
import logging

logger = logging.getLogger(__name__)

class ElasticsearchService:
    def __init__(self):
        self.client = Elasticsearch([settings.ELASTICSEARCH_URL])
        self.index_name = settings.ELASTICSEARCH_INDEX
        self._create_index()
    
    def _create_index(self):
        """Create Elasticsearch index with proper mapping"""
        if not self.client.indices.exists(index=self.index_name):
            mapping = {
                "mappings": {
                    "properties": {
                        "text": {"type": "text", "analyzer": "standard"},
                        "embedding": {
                            "type": "dense_vector",
                            "dims": settings.EMBEDDING_DIMENSION,
                            "index": True,
                            "similarity": "cosine"
                        },
                        "document_id": {"type": "keyword"},
                        "chunk_id": {"type": "integer"},
                        "filename": {"type": "keyword"},
                        "file_type": {"type": "keyword"},
                        "upload_date": {"type": "date"},
                        "metadata": {"type": "object"}
                    }
                }
            }
            self.client.indices.create(index=self.index_name, body=mapping)
            logger.info(f"Created index: {self.index_name}")
    
    def index_chunk(self, chunk: Dict[str, Any]) -> str:
        """Index a single chunk"""
        response = self.client.index(
            index=self.index_name,
            document=chunk
        )
        return response['_id']

    # def index_document_metadata(self, metadata: Dict[str, Any]) -> str:
    #     """
    #     Index document-level metadata (no embedding).
    #     Prevent duplicate filename entries (update instead of insert).
    #     """

    #     # Build source doc
    #     doc = {
    #         "document_id": metadata.get("document_id"),
    #         "filename": metadata.get("filename"),
    #         "upload_date": metadata.get("uploaded_at"),
    #         "size": metadata.get("size"),
    #         "metadata": metadata,
    #         "text": "",
    #         "chunk_id": -1,
    #         "file_type": metadata.get("file_type", "unknown"),
    #         "embedding": None
    #     }

    #     # ✅ Check if filename already exists
    #     existing = self.find_document_by_filename(metadata.get("filename"))
    #     if existing:
    #         existing_id = existing["_id"]

    #         # ✅ update existing entry instead of duplicating
    #         self.client.update(
    #             index=self.index_name,
    #             id=existing_id,
    #             body={"doc": doc}
    #         )
    #         logger.info(f"Updated document metadata → {metadata.get('filename')}")
    #         return existing_id

    #     # ✅ Otherwise create new
    #     response = self.client.index(
    #         index=self.index_name,
    #         document=doc
    #     )

    #     logger.info(f"Indexed new document metadata → {metadata.get('filename')}")
    #     return response["_id"]

    
    def search_documents(
        self,
        query_text: str,
        query_embedding: List[float],
        k: int = 5,
        document_filter: dict | None = None
    ) -> List[Dict]:
        """
        Hybrid search using:
        - script_score for vector similarity
        - match query for lexical relevance
        """

        base_query = {
            "bool": {
                "must": [
                    {
                        "match": {
                            "text": query_text
                        }
                    }
                ]
            }
        }

        # Optional document filtering
        if document_filter:
            base_query["bool"]["filter"] = [
                {"term": {key: value}} for key, value in document_filter.items()
            ]

        query = {
            "size": k,
            "query": {
                "script_score": {
                    "query": base_query,
                    "script": {
                        # SAFE cosine similarity
                        "source": """
                            if (doc['embedding'].size() == 0) {
                                return 0.0;
                            }
                            return cosineSimilarity(params.query_vector, 'embedding') + 1.0;
                        """,
                        "params": {
                            "query_vector": query_embedding
                        }
                    }
                }
            },
            "_source": ["text", "filename", "document_id", "chunk_id", "metadata"]
        }

        response = self.client.search(
            index=self.index_name,
            body=query
        )

        results = []
        for hit in response["hits"]["hits"]:
            results.append({
                "text": hit["_source"]["text"],
                "filename": hit["_source"].get("filename", "Unknown"),
                "score": hit["_score"],
                "metadata": hit["_source"].get("metadata", {})
            })

        return results



    def delete_document(self, document_id: str):
        """Deletes all chunks for a given document_id."""
        try:
            response = self.client.delete_by_query(
                index=self.index_name,
                body={
                    "query": {"term": {"document_id": document_id}}
                }
            )
            logger.info(f"Deleted {response['deleted']} chunks for document_id={document_id}")
        except Exception as e:
            logger.error(f"Error deleting document {document_id}: {str(e)}")
            raise



    def delete_all_documents(self) -> Dict:
        try:
            if not self.client.indices.exists(index=self.index_name):
                return {"success": False, "message": f"Index '{self.index_name}' not found."}

            response = self.client.delete_by_query(
                index=self.index_name,
                body={"query": {"match_all": {}}}
            )

            deleted_count = response.get("deleted", 0)
            self.client.indices.refresh(index=self.index_name)
            logger.info(f"Deleted {deleted_count} documents from index '{self.index_name}'")

            return {"success": True, "deleted_count": deleted_count}

        except Exception as e:
            logger.error(f"Error deleting all documents: {e}")
            return {"success": False, "error": str(e)}
   
    def get_all_documents(self) -> List[Dict]:
        """Get list of all unique documents"""
        query = {
            "size": 0,
            "aggs": {
                "unique_documents": {
                    "terms": {"field": "document_id", "size": 1000},
                    "aggs": {
                        "filename": {"terms": {"field": "filename"}},
                        "upload_date": {"max": {"field": "upload_date"}}
                    }
                }
            }
        }
        
        response = self.client.search(index=self.index_name, body=query)
        documents = []
        for bucket in response['aggregations']['unique_documents']['buckets']:
            documents.append({
                "document_id": bucket['key'],
                "filename": bucket['filename']['buckets'][0]['key'] if bucket['filename']['buckets'] else 'Unknown',
                "chunk_count": bucket['doc_count'],
                "upload_date": bucket['upload_date'].get('value_as_string', 'Unknown')
            })
        return documents


    def find_document_by_filename(self, filename: str):
        query = {
            "query": {
                "term": {
                    "filename.keyword": filename
                }
            }
        }
        results = self.client.search(index=self.index_name, body=query)
        hits = results.get("hits", {}).get("hits", [])
        return hits[0] if hits else None



# Instantiate the service
es_service = ElasticsearchService()