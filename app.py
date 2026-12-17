from fastapi.responses import HTMLResponse
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import requests
import html
import re
from urllib.parse import quote

app = FastAPI(title="FEDDY AI")

class SearchRequest(BaseModel):
    prompt: str

@app.get("/health")
def health():
    return {"status": "FEDDY is online"}

@app.post("/api/search")
def search(request: SearchRequest):

    question = request.prompt.strip()

    if not question:
        raise HTTPException(400, "Enter a question")

    try:
        response = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": question,
                "srlimit": 5,
                "format": "json"
            },
            headers={"User-Agent": "FEDDYAssistant/1.0"},
            timeout=20
        )

        response.raise_for_status()
        results = response.json().get(
            "query", {}
        ).get("search", [])

        if not results:
            return {
                "answer": "No information found.",
                "sources": []
            }

        summaries = []
        sources = []

        for item in results:
            title = item["title"]

            snippet = re.sub(
                r"<.*?>", "",
                item.get("snippet", "")
            )

            summaries.append(
                title + ": " + html.unescape(snippet)
            )

            sources.append({
                "title": title,
                "url": "https://en.wikipedia.org/wiki/"
                + quote(title.replace(" ", "_"))
            })

        return {
            "answer": "\n\n".join(summaries),
            "sources": sources
        }

    except requests.RequestException:
        raise HTTPException(
            503, "Search service unavailable"
        )
      
@app.get("/", response_class=HTMLResponse)
def home():
    with open("index.html", encoding="utf-8") as file:
        return file.read()