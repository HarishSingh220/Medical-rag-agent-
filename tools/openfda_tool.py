import requests
from urllib.parse import quote
from langchain_core.tools import tool


@tool
def openfda_search(drug_name: str) -> dict:
    """
    Search OpenFDA for drug information on a single drug.

    If the user asks about multiple drugs (e.g. a comparison),
    call this tool once per drug, one call per name — do not
    try to pass multiple drug names in a single call.

    Use this tool ONLY when the user asks about:
    - Drug side effects
    - Drug warnings
    - Drug indications
    - Drug dosage
    - FDA label information
    - Drug safety

    Do NOT use this tool for:
    - Latest medical research
    - Clinical trials
    - Questions about uploaded PDFs
    - General medical definitions
    """
    clean_name = drug_name.strip()
    encoded_name = quote(clean_name)
    print(f">>> OPENFDA TOOL EXECUTED for '{clean_name}' <<<")

    # Search across both generic_name AND brand_name
    url = (
        f"https://api.fda.gov/drug/label.json"
        f'?search=openfda.generic_name:"{encoded_name}"+openfda.brand_name:"{encoded_name}"'
        f"&limit=1"
    )

    try:
        response = requests.get(url, timeout=12)

        # OpenFDA returns HTTP 404 if no exact match is found
        if response.status_code == 404:
            return {
                "drug": clean_name,
                "results": [],
                "error": f"No FDA label found for '{clean_name}'. Try using the primary generic or brand name.",
            }

        response.raise_for_status()
        data = response.json()

        drugs = []
        for result in data.get("results", []):
            openfda = result.get("openfda", {})

            # Helper for safe text extraction and trimming
            def get_field(key, max_len=400):
                val = result.get(key) or openfda.get(key)
                if val and isinstance(val, list) and len(val) > 0:
                    return val[0][:max_len].strip()
                return "Not Available"

            drugs.append(
                {
                    "brand_name": (openfda.get("brand_name") or ["Unknown"])[0],
                    "generic_name": (openfda.get("generic_name") or ["Unknown"])[0],
                    "manufacturer": (openfda.get("manufacturer_name") or ["Unknown"])[0],
                    "indications": get_field("indications_and_usage", 400),
                    "warnings": (
                        get_field("warnings", 400)
                        if "warnings" in result
                        else get_field("boxed_warning", 400)
                    ),
                    "adverse_reactions": get_field("adverse_reactions", 400),
                    "dosage": get_field("dosage_and_administration", 300),
                }
            )

        return {"drug": clean_name, "results": drugs}

    except requests.exceptions.RequestException as e:
        return {"drug": clean_name, "results": [], "error": f"FDA API request failed: {str(e)}"}