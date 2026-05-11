from fastapi import APIRouter, HTTPException
from app.services.elasticsearch_service import es

router = APIRouter(prefix="/api/documents")

@router.delete("/{doc_id}")
async def delete_document(doc_id: str):
    """
    Delete a document and its chunks from Elasticsearch by document_id.
    """
    index_name = "mantra_documents"

    # Check if document exists
    result = es.search(index=index_name, body={"query": {"match": {"document_id": doc_id}}})
    if result["hits"]["total"]["value"] == 0:
        raise HTTPException(status_code=404, detail="Document not found")

    # Delete all chunks related to this document
    es.delete_by_query(
        index=index_name,
        body={"query": {"match": {"document_id": doc_id}}}
    )

    return {"message": f"Document {doc_id} deleted successfully."}