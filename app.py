
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from ddgs import DDGS
import requests
import html
import re
from urllib.parse import quote

app = FastAPI(title="FEDDY AI")


class SearchRequest(BaseModel):
    prompt: str


@app.get("/")
def home():
    with open("index.html", encoding="utf-8") as file:
        return HTMLResponse(file.read())


@app.get("/health")
def health():
    return {"status": "FEDDY is online"}


@app.post("/api/search")
def search(request: SearchRequest):

    question = request.prompt.strip()

    if not question:
        raise HTTPException(400, "Enter a question")

    try:
        results = DDGS().text(
            question,
            max_results=5
        )

        summaries = []
        sources = []

        for item in results:

            title = item.get("title", "")
            body = item.get("body", "")
            url = item.get("href", "")

            if title or body:
                summaries.append(
                    title + "\n" + body
                )

            if url:
                sources.append({
                    "title": title or "Open source",
                    "url": url
                })

        if not summaries:
            return {
                "answer": "No web results found. Try another question.",
                "sources": []
            }

        return {
            "answer": "\n\n".join(summaries),
            "sources": sources
        }

    except Exception:
        raise HTTPException(
            503,
            "Web search is temporarily unavailable. Please try again."
        )
