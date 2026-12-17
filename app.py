
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from ddgs import DDGS
from urllib.parse import urlparse
import re

app = FastAPI(title="FEDDY AI")


class SearchRequest(BaseModel):
    prompt: str


@app.get("/")
def home():
    with open("index.html", encoding="utf-8") as file:
        return HTMLResponse(file.read())


@app.get("/health")
def health():
    return {"status": "FEDDY PDF Finder is online"}


def clean_text(text):
    return re.sub(r"\s+", " ", text or "").strip()


def search_web(query):
    return list(DDGS().text(query, max_results=10))


@app.post("/api/search")
def search(request: SearchRequest):

    question = request.prompt.strip()

    if not question:
        raise HTTPException(400, "Enter a question")

    try:
        queries = [
            question + ' "question paper" filetype:pdf',
            question + ' "previous year question paper"',
            "VTU " + question + " question paper PDF",
            "site:vtu.ac.in question paper PDF " + question
        ]

        pdf_sources = []
        website_sources = []
        seen = set()

        for query in queries:
            results = search_web(query)

            for item in results:
                url = item.get("href", "")

                if not url.startswith(("https://", "http://")):
                    continue

                if url in seen:
                    continue

                seen.add(url)

                title = clean_text(item.get("title", ""))
                body = clean_text(item.get("body", ""))
                host = urlparse(url).hostname or ""
                path = urlparse(url).path.lower()

                # Reject unrelated general information
                text = (title + " " + body + " " + url).lower()

                if not any(word in text for word in [
                    "question paper", "questionpaper",
                    "qp", "exam paper", "model paper"
                ]):
                    continue

                result = {
                    "title": title or "Question paper",
                    "url": url,
                    "description": body
                }

                if path.endswith(".pdf"):
                    pdf_sources.append(result)
                else:
                    website_sources.append(result)

        # Official VTU links first when available
        def priority(item):
            host = urlparse(item["url"]).hostname or ""
            return 0 if host == "vtu.ac.in" or host.endswith(".vtu.ac.in") else 1

        pdf_sources.sort(key=priority)
        website_sources.sort(key=priority)

        sources = pdf_sources + website_sources

        return {
            "answer": (
                f"Found {len(pdf_sources)} direct PDF candidates "
                f"and {len(website_sources)} related websites. "
                "Verify the subject code, scheme and exam year before downloading."
                if sources else
                "No matching question papers were found. Try including the subject code or scheme."
            ),
            "pdf_count": len(pdf_sources),
            "website_count": len(website_sources),
            "sources": sources
        }

    except Exception:
        raise HTTPException(
            503,
            "Question paper search is temporarily unavailable."
        )
