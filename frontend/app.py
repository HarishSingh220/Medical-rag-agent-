import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import streamlit as st
import os
import shutil
import uuid
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from backend.database import conn, cursor
from backend.process_uploaded_docs import process_uploaded_files
from backend.chatbot import chatbot_base, retrieve_all_threads, delete_thread_checkpoint

# -------------------- page config -------------------------
st.set_page_config(page_title="Medical Assistant", page_icon="🩺", layout="wide")

# -------------------- functions ---------------------------

def generate_thread_id():
    unique = uuid.uuid4().hex[:12]
    return f"chat_{unique}"

def reset_chat():
    thread_id = generate_thread_id()
    st.session_state["thread_id"] = thread_id
    add_thread(thread_id)
    st.session_state["message_history"] = []
    
def add_thread(thread_id):
    if thread_id not in st.session_state["chat_threads"]:
        st.session_state["chat_threads"].append(thread_id)

def load_conversation(thread_id):
    state = chatbot_base.get_state(config={"configurable": {"thread_id": thread_id}})
    return state.values.get("messages", [])

def thread_document_metadata(thread_id):
    docs = st.session_state.processed_uploads.get(thread_id, {})
    if not docs:
        return None
    return list(docs.values())[-1]

PDF_BASE_DIR = "uploaded_pdfs"

def delete_thread_data_from_db(thread_id):
    """
    Placeholder for database deletion logic.
    Add your SQL queries here to delete records associated with this thread.
    """
    delete_thread_checkpoint(thread_id)
    try:
        # Example (uncomment and modify based on your schema):
        # cursor.execute("DELETE FROM messages WHERE thread_id = %s", (thread_id,))
        # cursor.execute("DELETE FROM documents WHERE thread_id = %s", (thread_id,))
        # conn.commit()
        pass
    except Exception as e:
        st.error(f"Error deleting from database: {e}")

def delete_thread(thread_id_to_delete):
    # 1. Remove from session state threads list
    if thread_id_to_delete in st.session_state["chat_threads"]:
        st.session_state["chat_threads"].remove(thread_id_to_delete)

    # 2. Delete the thread's folder in 'uploaded_pdfs'
    thread_pdf_dir = os.path.join(PDF_BASE_DIR, thread_id_to_delete)
    if os.path.exists(thread_pdf_dir):
        try:
            shutil.rmtree(thread_pdf_dir)
        except Exception as e:
            st.error(f"Error deleting PDF directory '{thread_pdf_dir}': {e}")


    # 4. Clear associated metadata from session memory
    if thread_id_to_delete in st.session_state["processed_uploads"]:
        del st.session_state["processed_uploads"][thread_id_to_delete]

    # 5. Delete conversation/document entries from your database
    delete_thread_data_from_db(thread_id_to_delete)

    # 6. Reset chat session if active thread was deleted
    if st.session_state.get("thread_id") == thread_id_to_delete:
        reset_chat()

# -------------------- session states --------------------------

if "message_history" not in st.session_state:
    st.session_state["message_history"] = []

if "chat_threads" not in st.session_state:
    st.session_state["chat_threads"] = retrieve_all_threads()

if "thread_id" not in st.session_state:
    st.session_state["thread_id"] = generate_thread_id()

if "processed_uploads" not in st.session_state:
    st.session_state.processed_uploads = {}

# ------------- initializing session_states ----------------

add_thread(st.session_state["thread_id"])

thread_key = str(st.session_state["thread_id"])
thread_docs = st.session_state["processed_uploads"].setdefault(thread_key, {})
threads = st.session_state["chat_threads"][::-1]
selected_thread = None

# ------------------------ side bar -------------------------------------------------

with st.sidebar:
    st.title("🩺 Medical Assistant")
    st.caption(f"**Current Thread:** `{thread_key}`")

    if st.button("➕ New Chat", use_container_width=True, type="primary"):
        reset_chat()
        st.rerun()
    
    st.divider()
    
    # --- Document Upload Section ---
    st.subheader("📄 Document Context")
    if thread_docs:
        latest_doc = list(thread_docs.values())[-1]
        st.success(
            f"**Active PDF:** {latest_doc.get('filename')}\n\n"
            f"*{latest_doc.get('chunks')} chunks | {latest_doc.get('pages')} pages*"
        )
    else:
        st.info("No PDF indexed for this thread.")

    uploaded_files = st.file_uploader("Upload Medical PDFs", type="pdf", accept_multiple_files=True)

    if uploaded_files:
        if st.button("Process PDFs", use_container_width=True):
            new_files = [
                file for file in uploaded_files
                if file.file_id not in thread_docs
            ]

            if new_files:
                with st.spinner("Processing documents..."):
                    try:
                        results = process_uploaded_files(thread_key, new_files)

                        for file in new_files:
                            meta = results.get(file.name)
                            if meta:
                                thread_docs[file.file_id] = {
                                    "filename": file.name,
                                    "chunks": meta["chunks"],
                                    "pages": meta["pages"],
                                }

                        if results:
                            st.success("Files processed successfully!")
                        else:
                            st.info(
                                "These files were already indexed in an earlier "
                                "session; counts aren't available without a schema "
                                "change to store them."
                            )
                    except Exception as e:
                        st.error(f"Error processing PDFs: {e}")
            else:
                st.info("These files have already been processed for this chat.")

    st.divider()
    
    # --- Past Conversations Section ---
    st.subheader("💬 Past Conversations")
    if not threads:
        st.caption("No past conversations yet.")
    else:
        for t_id in threads:
            # Create columns for the load button and delete button
            col1, col2 = st.columns([4, 1])
            with col1:
                # Highlight the active thread visually
                is_active = (t_id == thread_key)
                btn_label = f"📍 {t_id}" if is_active else f"📝 {t_id}"
                
                if st.button(btn_label, key=f"side-thread-{t_id}", use_container_width=True):
                    selected_thread = t_id
            with col2:
                # Delete button
                if st.button("🗑️", key=f"del-thread-{t_id}", help="Delete Thread"):
                    delete_thread(t_id)
                    st.rerun()

# ----------------------- main code ---------------------------

st.title("How can I help you today?")
if not st.session_state["message_history"]:
    st.markdown("Upload a medical document in the sidebar to get started, or ask a general medical question below.")

# Chat area
for message in st.session_state["message_history"]:
    avatar = "👤" if message["role"] == "user" else "🩺"
    with st.chat_message(message["role"], avatar=avatar):
        st.markdown(message["content"])

user_input = st.chat_input("Ask about your document or use tools...")

if user_input:
    st.session_state["message_history"].append({"role": "user", "content": user_input})
    with st.chat_message("user", avatar="👤"):
        st.markdown(user_input)

    CONFIG = {
        "configurable": {"thread_id": thread_key},
        "metadata": {"thread_id": thread_key},
        "run_name": "chat_turn",
    }

    with st.chat_message("assistant", avatar="🩺"):
        status_holder = {"box": None}

        def ai_only_stream():
            for message_chunk, metadata in chatbot_base.stream(
                {
                "messages": [HumanMessage(content=user_input)],
                "question": user_input,
                "thread_id": thread_key,
                },
            config=CONFIG,
            stream_mode="messages",
            ):
                if metadata.get("langgraph_node") not in ("chat_node", "tools"):
                    continue

                if isinstance(message_chunk, ToolMessage):
                    tool_name = getattr(message_chunk, "name", "tool")
                    if status_holder["box"] is None:
                        status_holder["box"] = st.status(
                            f"🔧 Using `{tool_name}` …", expanded=True
                        )
                    else:
                        status_holder["box"].update(
                            label=f"🔧 Using `{tool_name}` …",
                            state="running",
                            expanded=True,
                        )

                if isinstance(message_chunk, AIMessage):
                    yield message_chunk.content

        ai_message = st.write_stream(ai_only_stream())

        if status_holder["box"] is not None:
            status_holder["box"].update(
                label="✅ Tool finished", state="complete", expanded=False
            )

    st.session_state["message_history"].append(
        {"role": "assistant", "content": ai_message}
    )

    doc_meta = thread_document_metadata(thread_key)
    if doc_meta:
        st.caption(
            f"**Reference:** {doc_meta.get('filename')} "
            f"*(Chunks: {doc_meta.get('chunks')} | Pages: {doc_meta.get('pages')})*"
        )

# Thread switching trigger (placed at the end to ensure smooth state transition)
if selected_thread:
    st.session_state["thread_id"] = selected_thread
    messages = load_conversation(selected_thread)

    temp_messages = []
    for msg in messages:
        role = "user" if isinstance(msg, HumanMessage) else "assistant"
        temp_messages.append({"role": role, "content": msg.content})
    st.session_state["message_history"] = temp_messages
    st.rerun()