from langchain_groq import ChatGroq
from langchain_huggingface import ChatHuggingFace, HuggingFaceEmbeddings, HuggingFaceEndpoint
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
load_dotenv()

llm1 = ChatOpenAI(
    model="gpt-5.4-nano-2026-03-17",
    temperature=0,
)


llm2 = ChatGroq(
    model="openai/gpt-oss-20b",
    temperature=0.3,
    reasoning_effort="low",
)


llm3 = ChatGroq(
    model="llama-3.3-70b-versatile",
    temperature=0
)


embeddings = HuggingFaceEmbeddings(
    model_name="BAAI/bge-base-en-v1.5"
)