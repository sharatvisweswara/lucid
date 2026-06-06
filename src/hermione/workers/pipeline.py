from hermione.workers import app


@app.task(name="process_document")
async def process_document(document_id: str) -> None:
    """Placeholder for the document processing pipeline."""
