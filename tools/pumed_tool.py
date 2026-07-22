from langchain_core.tools import tool
from Bio import Entrez, Medline

# Replace with your own email (required by NCBI)
Entrez.email = "harishsingh9.sosehn@gmail.com"

def optimize_query(topic: str):
    topic = topic.lower()

    replacements = {
        "latest research on": "",
        "recent research on": "",
        "studies on": "",
        "papers on": "",
        "show me": "",
        "what is": ""
    }

    for k, v in replacements.items():
        topic = topic.replace(k, v)

    return topic.strip()
@tool
def pubmed_search(query: str) -> dict:
    """
    Search PubMed using concise PubMed search keywords.
    Convert the user's request into a SHORT PubMed keyword query.
    The query should be a short keyword search, not a natural language question.
    Avoid Long sentences

    Examples:

    User: Latest research on Alzheimer's disease
    Tool Query: Alzheimer disease

    User: Clinical trials for semaglutide
    Query: semaglutide AND clinical trial

    User: Biomarkers for Parkinson's disease
    Tool Query: Parkinson disease AND biomarker

    Use this tool ONLY when the user asks for:
    - Recent research
    - Scientific studies
    - Clinical trials
    - Systematic reviews
    - Meta-analyses
    - Evidence from biomedical literature

    """
    query = optimize_query(query)
    try:
        search_handle = Entrez.esearch(
            db="pubmed",
            term=query,
            retmax=3,
            sort="relevance"
        )

        search_results = Entrez.read(search_handle)
        search_handle.close()

        ids = search_results["IdList"]

        if not ids:
            return {
                "query": query,
                "papers": []
            }

        
        fetch_handle = Entrez.efetch(
            db="pubmed",
            id=",".join(ids),
            rettype="medline",
            retmode="text"
        )

        records = Medline.parse(fetch_handle)

        papers = []

        for record in records:
            abstract = record.get("AB", "")

            if len(abstract) > 1200:
                abstract = abstract[:1200] + "..."

            papers.append(
                {
                    "pmid": record.get("PMID", ""),
                    "title": record.get("TI", ""),
                    "journal": record.get("JT", ""),
                    "publication_date": record.get("DP", ""),
                    "authors": record.get("AU", []),
                    "abstract": abstract
                }
            )

        fetch_handle.close()

        return {
            "query": query,
            "papers": papers
        }

    except Exception as e:
        return {
            "query": query,
            "error": str(e),
            "papers": []
        }