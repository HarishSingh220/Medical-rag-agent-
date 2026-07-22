import os
import hashlib
from langchain_community.document_loaders import PyMuPDFLoader
from backend.database import conn, cursor
from backend.retrieval import get_uploaded_parent_retriever, parent_splitter


def get_max_batch_size(vectorstore, fallback=4000):
    try:
        return vectorstore._collection._client.get_max_batch_size()
    except Exception:
        return fallback


def stable_id(thread_id, filename, content):
    raw = f"{thread_id}:{filename}:{content}".encode("utf-8")
    return f"up_{hashlib.sha256(raw).hexdigest()}"


def ingest_parent_documents(retriever, parent_docs, max_batch_size):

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
        parent_id = stable_id(
            parent_doc.metadata.get("thread_id", ""),
            parent_doc.metadata.get("filename", ""),
            parent_doc.page_content,
        )
        parent_doc.metadata[id_key] = parent_id

        children = retriever.child_splitter.split_documents([parent_doc])
        for i, child in enumerate(children):
            child.metadata.update(parent_doc.metadata)
            child.metadata[id_key] = parent_id
            child_buffer.append(child)
            child_id_buffer.append(f"{parent_id}_child_{i}")

        parent_buffer.append((parent_id, parent_doc))

        if len(child_buffer) >= max_batch_size - 50:
            flush()

    flush()


def process_uploaded_files(thread_id, uploaded_files):
    
    folder = f"uploaded_pdfs/{thread_id}"
    os.makedirs(folder, exist_ok=True)

    parent_retriever = get_uploaded_parent_retriever(thread_id)
    max_batch = get_max_batch_size(parent_retriever.vectorstore)

    results = {}

    for uploaded_file in uploaded_files:

        exists = cursor.execute(
            """
            SELECT 1
            FROM documents
            WHERE thread_id=? AND filename=?
            """,
            (thread_id, uploaded_file.name)
        ).fetchone()

        if exists:
            continue

        save_path = os.path.join(folder, uploaded_file.name)

        with open(save_path, "wb") as f:
            f.write(uploaded_file.getbuffer())

        cursor.execute(
            """
            INSERT INTO documents(thread_id, filename, filepath)
            VALUES (?, ?, ?)
            """,
            (thread_id, uploaded_file.name, save_path)
        )

        loader = PyMuPDFLoader(save_path)
        docs = loader.load()

        for doc in docs:
            doc.metadata["thread_id"] = thread_id
            doc.metadata["filename"] = uploaded_file.name

        parent_docs = parent_splitter.split_documents(docs)

        ingest_parent_documents(parent_retriever, parent_docs, max_batch)

        results[uploaded_file.name] = {
            "pages": len(docs),
            "chunks": len(parent_docs),
        }

    conn.commit()
    return results