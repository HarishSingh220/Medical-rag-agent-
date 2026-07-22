from backend.llms import llm2
from backend.vector_store import vector_store_chroma, medical_store
from langchain_classic.retrievers.multi_query import MultiQueryRetriever
from langchain_community.retrievers import BM25Retriever
from langchain_classic.retrievers import ParentDocumentRetriever, EnsembleRetriever
from langchain_classic.retrievers.document_compressors import CrossEncoderReranker
from langchain_community.cross_encoders import HuggingFaceCrossEncoder
from langchain_community.storage.sql import SQLStore
from langchain_classic.storage import create_kv_docstore
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy import create_engine
from dotenv import load_dotenv
import pickle 
import os
load_dotenv()

#-------------------------------------------------------------------------------------


parent_splitter = RecursiveCharacterTextSplitter(chunk_size=1500, chunk_overlap=200)
child_splitter = RecursiveCharacterTextSplitter(chunk_size=300, chunk_overlap=50)

#------------------------------------------------------------------------------------------
#            DATABASES


medical_engine = create_engine("sqlite:///medical_parents.db")
uploaded_engine = create_engine("sqlite:///uploaded_parents.db")


medical_sql_store = SQLStore(namespace="medical_parents", engine=medical_engine)
medical_sql_store.create_schema() 
medical_parent_store = create_kv_docstore(medical_sql_store)

uploaded_sql_store = SQLStore(namespace="uploaded_parents", engine=uploaded_engine)
uploaded_sql_store.create_schema()  
uploaded_parent_store = create_kv_docstore(uploaded_sql_store)


#-----------------------------------------------------------------------------------------
#  INDIVIDUAL RETRIEVERS 

def create_medical_bm25_retriever():

    with open("medical_chunks.pkl", "rb") as f:
        chunks = pickle.load(f)
    bm25 = BM25Retriever.from_documents(chunks)
    bm25.k = 3
    return bm25


def build_medical_parent_retriever():

    return ParentDocumentRetriever(
        vectorstore=medical_store,
        docstore=medical_parent_store,
        child_splitter=child_splitter,
        parent_splitter=parent_splitter,
        search_type="mmr",
        search_kwargs={
            "k": 3,
            "fetch_k": 10,
            "lambda_mult": 0.5
        }
    )

bm25_medical = create_medical_bm25_retriever()
vector_medical_parent = build_medical_parent_retriever()

medical_ensemble_base = EnsembleRetriever(
    retrievers=[bm25_medical, vector_medical_parent],
    weights=[0.4, 0.6],
)

# Apply Multi-Query expansion at the Ensemble level, NOT inside the parent store
medical_ensemble_mq = MultiQueryRetriever.from_llm(
    retriever=medical_ensemble_base,
    llm=llm2,
)


#----------------------------------------------------------------------------------------------

def get_uploaded_parent_retriever(thread_id):
    
    return ParentDocumentRetriever(
        vectorstore=vector_store_chroma,
        docstore=uploaded_parent_store,
        child_splitter=child_splitter,
        parent_splitter=parent_splitter,
        search_type="mmr",
        search_kwargs={
            "k": 3,
            "fetch_k": 20,
            "lambda_mult": 0.5,
            "filter": {
                "thread_id": thread_id
            }
        }
    )

#-----------------------------------------------------------------------------------------------


rerank_model = HuggingFaceCrossEncoder(model_name="BAAI/bge-reranker-base")
compressor = CrossEncoderReranker(model=rerank_model, top_n=3)


#  INTEGRATED RETRIEVAL PIPELINE
# -----------------------------------------------------------------------------------------

def retrieve(query, thread_id):
    
    uploaded_retriever = get_uploaded_parent_retriever(thread_id)
    raw_uploaded_parents = uploaded_retriever.invoke(query)
    raw_medical_parents = medical_ensemble_mq.invoke(query)
    
    seen_ids = set()
    combined_candidates = []
    
    for doc in (raw_uploaded_parents + raw_medical_parents):
        doc_id = doc.metadata.get('doc_id') or hash(doc.page_content)
        if doc_id not in seen_ids:
            seen_ids.add(doc_id)
            combined_candidates.append(doc)
            
    if not combined_candidates:
        print("No match signatures captured in the current local infrastructure.")
        return []
    
    final_reranked_docs = compressor.compress_documents(
        documents=combined_candidates, 
        query=query
    )
    
    return final_reranked_docs


