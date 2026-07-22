import os
import hashlib
import pickle
import fitz
from langchain_core.documents import Document
from backend.vector_store import medical_store
from backend.retrieval import build_medical_parent_retriever, parent_splitter


def get_max_batch_size(vectorstore, fallback=4000):
    
    try:
        return vectorstore._collection._client.get_max_batch_size()
    except Exception:
        return fallback


def stable_parent_id(chunk):
    
    raw = (chunk.metadata.get("filename", "") + chunk.page_content).encode("utf-8")
    return f"med_{hashlib.sha256(raw).hexdigest()}"


def add_parent_documents(retriever, parent_docs, max_batch_size):
    
    id_key = retriever.id_key  

    parent_buffer = []    
    child_buffer = []    
    child_id_buffer = [] 

    def flush():
        if not child_buffer:
            return
        retriever.vectorstore.add_documents(child_buffer, ids=child_id_buffer)
        retriever.docstore.mset(parent_buffer)
        parent_buffer.clear()
        child_buffer.clear()
        child_id_buffer.clear()

    for parent_doc in parent_docs:
        parent_id = stable_parent_id(parent_doc)
        parent_doc.metadata[id_key] = parent_id

        children = retriever.child_splitter.split_documents([parent_doc])
        for i, child in enumerate(children):
            child.metadata.update(parent_doc.metadata)
            child.metadata[id_key] = parent_id
            child_buffer.append(child)
            child_id_buffer.append(f"{parent_id}_child_{i}")

        parent_buffer.append((parent_id, parent_doc))

        # Flush before the *next* parent's children could push us over the
        # limit — headroom of 50 comfortably covers a single parent's worth
        # of children (1500-char parent / 300-char children ~= 5-7 max).
        if len(child_buffer) >= max_batch_size - 50:
            flush()

    flush()  # remaining leftovers


def ingest_medical_directory(folder_path="medical_data", pickle_out="medical_chunks.pkl", reset_store=True):

    if not os.path.exists(folder_path):
        print(f"Error: Target directory '{folder_path}' does not exist.")
        return

    raw_pages = []

    print(f"Scanning '{folder_path}' for medical reference documents...")
    for filename in os.listdir(folder_path):
        if filename.endswith(".pdf"):
            pdf_path = os.path.join(folder_path, filename)
            try:
                with fitz.open(pdf_path) as pdf:
                    for page_num, page in enumerate(pdf):
                        text = page.get_text().strip()
                        if not text:
                            continue

                        raw_pages.append(Document(
                            page_content=text,
                            metadata={
                                "filename": filename,
                                "page": page_num + 1,
                                "category": "medical_reference"
                            }
                        ))
            except Exception as e:
                print(f"Failed parsing {filename}: {e}")

    if not raw_pages:
        print("No readable text captured from PDF documents.")
        return

    print("Creating parent chunks...")
    unified_parent_chunks = parent_splitter.split_documents(raw_pages)

    if reset_store:
        try:
            medical_store._collection.delete(where={})
        except Exception as e:
            print(f"Skipping store reset (may already be empty, or API differs by Chroma version): {e}")

    parent_retriever = build_medical_parent_retriever()
    max_batch = get_max_batch_size(parent_retriever.vectorstore)

    print(f"Ingesting {len(unified_parent_chunks)} parent chunks (batching under {max_batch} vectors per call)...")
    add_parent_documents(parent_retriever, unified_parent_chunks, max_batch)

    with open(pickle_out, "wb") as f:
        pickle.dump(unified_parent_chunks, f)

    print("--- Ingestion Completed Successfully ---")
    print(f"Processed: {len(raw_pages)} raw pages.")
    print(f"Saved: {len(unified_parent_chunks)} parent blocks to SQLite & '{pickle_out}'.")


if __name__ == "__main__":
    ingest_medical_directory()