
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from ddgs import DDGS
from urllib.parse import urlparse
import re
import logging

app = FastAPI(title="FEDDY AI")
logging.basicConfig(level=logging.INFO)


class SearchRequest(BaseModel):
    prompt: str


@app.get("/")
def home():
    with open("index.html", encoding="utf-8") as file:
        return HTMLResponse(file.read())


@app.get("/health")
def health():
    return {"status": "FEDDY is online"}


def clean_text(text):
    return re.sub(r"\s+", " ", text or "").strip()


@app.post("/api/search")
def search(request: SearchRequest):

    question = request.prompt.strip()

    if not question:
        raise HTTPException(400, "Enter a question")

    try:
        query = (
            question
            + ' "question paper" filetype:pdf'
        )

        with DDGS(timeout=20) as search_engine:
            results = search_engine.text(
                query,
                region="in-en",
                max_results=10,
                backend="auto"
            )

        pdf_sources = []
        website_sources = []
        seen = set()

        for item in results:

            url = item.get("href", "")

            if not url.startswith(("https://", "http://")):
                continue

            if url in seen:
                continue

            seen.add(url)

            title = clean_text(item.get("title", "Question paper"))
            description = clean_text(item.get("body", ""))

            path = urlparse(url).path.lower()

            result = {
                "title": title,
                "url": url,
                "description": description
            }

            if path.endswith(".pdf"):
                pdf_sources.append(result)
            else:
                website_sources.append(result)

        sources = pdf_sources + website_sources

        if pdf_sources:
            answer = (
                f"Found {len(pdf_sources)} direct PDF candidates. "
                "Check the paper details before using them."
            )
        elif website_sources:
            answer = (
                "Found related websites, but no direct PDF links. "
                "Check the websites for available downloads."
            )
        else:
            answer = (
                "No matching results found. Try another search."
            )

        return {
            "answer": answer,
            "pdf_count": len(pdf_sources),
            "website_count": len(website_sources),
            "sources": sources
        }

    except Exception as error:
        logging.exception("FEDDY search failed")

        raise HTTPException(
            503,
            f"Search service unavailable: {type(error).__name__}"
        )

 
