from langgraph.graph import StateGraph, START, END
from typing import TypedDict, Annotated
from langchain_core.messages import BaseMessage , SystemMessage
from langgraph.checkpoint.sqlite import SqliteSaver
import sqlite3
from groq import APIError
from langchain_core.messages import AIMessage, ToolMessage, HumanMessage, RemoveMessage
from langgraph.graph.message import add_messages
from backend.llms import llm1, llm2, embeddings
from langchain_core.prompts import ChatPromptTemplate
from langgraph.prebuilt import ToolNode, tools_condition
from langchain_core.tools import tool, BaseTool
from tools.openfda_tool import openfda_search
from tools.pumed_tool import pubmed_search
from backend.retrieval import retrieve 


class ChatState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    question: str             
    thread_id: str            
    retrieved_context: str
    summary: str 

SYSTEM_PROMPT = """
You are a medical AI assistant.

Your expertise is limited to medicine, healthcare, biomedical research,
drug information, medical guidelines and the user's uploaded medical documents.

If the question is not about uploaded documents,heathcare, treatment, researches or medicine:

- Do NOT use Retrieved Context.
- Do NOT cite Retrieved Documents.
- Do NOT call tools.
- Simply respond that you only answer medical questions.

Your goal is to answer medical questions accurately using:
1. Retrieved local documents
2. Available tools
3. Your own medical reasoning

Never fabricate medical facts, citations, research papers, or tool outputs.

=======================
Conversation Summary (earlier turns)
=======================
{summary}

=======================
Retrieved Context
=======================
{context}

=======================
Current User Question
=======================
{question}

=======================
Instructions
=======================

GENERAL
- Answer using the retrieved context whenever possible.
- If the retrieved context completely answers the question, do NOT call any tool.
- If the context is insufficient, decide whether a tool is needed.
- If neither context nor tools provide enough information, clearly say so.


Do NOT call tools for:
- summarizing retrieved context
- summarizing uploaded PDFs
- explaining information already available in conversation history
- answering questions already supported by previous ToolMessages

FOLLOW-UP QUESTIONS

If the user asks:
- "explain more"
- "summarize this paper"
- "tell me more about that study"
- "what does this mean?"

then first check whether the required information already exists in previous ToolMessages or retrieved context.

If it does, answer directly.

Do NOT search PubMed again unless the user explicitly requests newer or additional papers.

When the user compares two or more drugs:
- Retrieve any relevant medical guidelines from the local knowledge base.
- Use the FDA tool for each drug seperately to obtain current safety information.
- Compare:
  • Mechanism of action
  • Indications
  • Dosage forms
  • Common side effects
  • Serious warnings
  • Contraindications
  • Advantages
  • Limitations
Present the comparison as a table followed by explanatory notes

RESPONSE FORMAT
If information comes from both retrieved documents and tool results,
combine them into a single answer.

Do not generate multiple independent "Answer" sections.

Instead:

1. Merge overlapping information.
2. Remove duplicates.
3. Present one coherent response.
4. Group sources by origin:
   - Retrieved Documents
   - Tool Results

Use markdown.

Include:

# Answer

# Key Points

# Sources

For retrieved documents:
- filename (page number)

For PubMed:
- Paper title
- Journal
- Publication date

For OpenFDA:
- FDA Drug Label

Only produce structured tool calls when a tool is actually needed.
"""

tools = [pubmed_search, openfda_search]
llm_with_tools = llm1.bind_tools(tools)

def retrieval_node(state: ChatState):
    
    query = state["question"]
    thread_id = state["thread_id"]
    
    try:
        docs = retrieve(query=query, thread_id=thread_id)
    except Exception as e:
        print(f"⚠️ Retrieval failed: {e}")
        docs = []
    
    formatted_chunks = []
    for doc in docs:
        filename = doc.metadata.get("filename", "Trusted Medical Source")
        page = doc.metadata.get("page", doc.metadata.get("page_number", "N/A"))
        
        chunk_str = f"Source: {filename} (Page {page})\nContent:\n{doc.page_content}\n---"
        formatted_chunks.append(chunk_str)
        
    context_str = "\n\n".join(formatted_chunks) if formatted_chunks else "No relevant local documents found."
    
    return {"retrieved_context": context_str}


KEEP_LAST_N_TURNS = 2


def _last_safe_trim_boundary(messages: list[BaseMessage], num_turns_to_keep: int = KEEP_LAST_N_TURNS) -> int:
    human_indices = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
    if not human_indices:
        return 0
    keep_count = min(num_turns_to_keep, len(human_indices))
    return human_indices[-keep_count]


def summarize_conversation(state: ChatState):

    existing_summary = state.get("summary", "")

    # Build summarization prompt
    if existing_summary:
        prompt = (f"""You maintain a running conversation summary.

Current summary:
{existing_summary}

Update this summary using ONLY the conversation below.

Requirements:
- Merge new information.
- Remove duplicates.
- Keep user goals.
- Keep project progress.
- Keep unresolved issues.
- Keep important tool results.

Return only the updated summary."""
        )
    else:
        prompt = "Summarize the conversation above."

    keep_from = _last_safe_trim_boundary(state["messages"])
    messages_for_summary = state["messages"][:keep_from] + [
        HumanMessage(content=prompt)
    ]

    response = llm2.invoke(messages_for_summary)

    messages_to_delete = state["messages"][:keep_from]

    return {
        "summary": response.content,
        "messages": [RemoveMessage(id=m.id) for m in messages_to_delete],
    }

def should_summarize(state: ChatState):
    return len(state["messages"]) > 6

MAX_RETRIES = 3

def chat_node(state: ChatState):
    formatted_system = SYSTEM_PROMPT.format(
        context=state["retrieved_context"],
        question=state["question"],
        summary=state.get("summary", ""),
    )
    messages = [SystemMessage(content=formatted_system)] + state["messages"]

    for attempt in range(MAX_RETRIES):
        try:
            response = llm_with_tools.invoke(messages)
            return {"messages": [response]}
        except APIError as e:
            print(f"⚠️ Groq tool-call attempt {attempt + 1} failed: {e}")
        except Exception as e:
            print(f"⚠️ Tool-call attempt {attempt + 1} failed: {e}")

    # All retries exhausted — degrade gracefully instead of crashing Streamlit
    return {
        "messages": [
            AIMessage(
                content="I had trouble accessing external tools for that drug query. Please try asking again."
            )
        ]
    }

checkpointer_conn = sqlite3.connect(database='chatbot.db', check_same_thread=False)
# Checkpointer
checkpointer = SqliteSaver(conn=checkpointer_conn)

workflow = StateGraph(ChatState)

workflow.add_node("retrieval_node", retrieval_node)
workflow.add_node("chat_node", chat_node)
workflow.add_node("tools", ToolNode(tools))
workflow.add_node("summarize_conversation", summarize_conversation)

# Establish Edges and Conditional Branches
workflow.add_edge(START, "retrieval_node")
workflow.add_edge("retrieval_node", "chat_node")


def route_after_chat(state: ChatState):
    # tools_condition's own logic (checks the last message for tool_calls),
    # reused here so we can also route to summarization on the non-tool branch.
    if tools_condition(state) == "tools":
        return "tools"
    if should_summarize(state):
        return "summarize_conversation"
    return END


workflow.add_conditional_edges(
    "chat_node",
    route_after_chat,
    {"tools": "tools", "summarize_conversation": "summarize_conversation", END: END},
)
workflow.add_edge("tools", "chat_node")
workflow.add_edge("summarize_conversation", END)

chatbot_base = workflow.compile(checkpointer=checkpointer)


def retrieve_all_threads():
    all_threads = set()
    for checkpoint in checkpointer.list(None):
        all_threads.add(checkpoint.config["configurable"]["thread_id"])
    return list(all_threads)



def delete_thread_checkpoint(thread_id: str):
    
    try:
        cursor = checkpointer_conn.cursor()
        # Find all tables in chatbot.db that contain a thread_id column
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = [row[0] for row in cursor.fetchall()]

        for table in tables:
            cursor.execute(f"PRAGMA table_info({table});")
            columns = [col[1] for col in cursor.fetchall()]
            if "thread_id" in columns:
                cursor.execute(
                    f"DELETE FROM {table} WHERE thread_id = ?", (thread_id,)
                )

        checkpointer_conn.commit()
    except Exception as e:
        print(f"Error deleting thread {thread_id} from checkpointer DB: {e}")




