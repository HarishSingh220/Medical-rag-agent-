from backend.llms import embeddings
from langchain_chroma import Chroma

vector_store_chroma = Chroma(
 collection_name="medical_documents",
 embedding_function=embeddings,
 persist_directory="./uploaded_vector_store"
)

medical_store = Chroma(
    collection_name="external_data",
    persist_directory="./medical_vector_store",
    embedding_function=embeddings
)

if __name__ == "__main__":
    print("Resetting all vector collections...")
    try:
        medical_store.delete_collection()
        vector_store_chroma.delete_collection()
        print("Successfully cleared vector databases.")
    except Exception as e:
        print(f"Error resetting databases: {e}")

