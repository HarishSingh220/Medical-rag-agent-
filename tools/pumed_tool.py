"""PubMed search tool using NCBI E-utilities via Biopython."""
from __future__ import annotations

import logging
import os

from Bio import Entrez, Medline
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


def optimize_query(topic: str) -> str:
    topic = topic.lower()
    for phrase in ("latest research on", "recent research on", "studies on", "papers on", "show me", "what is"):
        topic = topic.replace(phrase, "")
    return topic.strip()


@tool
def pubmed_search(query: str) -> dict:
    """Search PubMed for biomedical papers, reviews and clinical trials."""
    clean_query = optimize_query(query)
    email = os.getenv("NCBI_EMAIL", "").strip()
    if not email:
        return {
            "query": clean_query,
            "papers": [],
            "error": "Configure NCBI_EMAIL with a contact email before using PubMed search.",
        }

    Entrez.email = email
    Entrez.tool = "MedAssistResearch"
    Entrez.api_key = os.getenv("NCBI_API_KEY") or None
    try:
        with Entrez.esearch(db="pubmed", term=clean_query, retmax=5, sort="relevance") as handle:
            ids = Entrez.read(handle).get("IdList", [])
        if not ids:
            return {"query": clean_query, "papers": []}

        with Entrez.efetch(
            db="pubmed", id=",".join(ids), rettype="medline", retmode="text"
        ) as handle:
            records = list(Medline.parse(handle))

        papers = []
        for record in records:
            pmid = record.get("PMID", "")
            abstract = record.get("AB", "")
            if len(abstract) > 2000:
                abstract = abstract[:2000].rstrip() + "..."
            papers.append({
                "pmid": pmid,
                "title": record.get("TI", ""),
                "journal": record.get("JT", ""),
                "publication_date": record.get("DP", ""),
                "authors": record.get("AU", []),
                "abstract": abstract,
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
            })
        return {"query": clean_query, "papers": papers}
    except Exception:
        logger.exception("PubMed search failed")
        return {"query": clean_query, "papers": [], "error": "PubMed search failed. Please retry later."}
