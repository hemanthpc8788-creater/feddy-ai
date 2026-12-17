
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from ddgs import DDGS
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
    return {"status": "FEDDY is online"}


def clean_text(text):
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def create_answer(question, results):
    parts = []

    for item in results:
        title = clean_text(item.get("title", ""))
        body = clean_text(item.get("body", ""))

        if body:
            parts.append(f"{title}: {body}" if title else body)

    if not parts:
        return "I couldn't find enough information. Please try another question."

    answer = (
        f"Your question: {question}\n\n"
        "Here is a summary of the information found online:\n\n"
        + "\n\n".join(parts[:5])
        + "\n\nPlease check the source links for details and verify important information."
    )

    return answer


@app.post("/api/search")
def search(request: SearchRequest):

    question = request.prompt.strip()

    if not question:
        raise HTTPException(400, "Enter a question")

    try:
        results = list(
            DDGS().text(question, max_results=5)
        )

        sources = []

        for item in results:
            url = item.get("href", "")

            if url.startswith(("https://", "http://")):
                sources.append({
                    "title": clean_text(item.get("title", "")) or "Open source",
                    "url": url
                })

        answer = create_answer(question, results)

        return {
            "answer": answer,
            "sources": sources
        }

    except Exception:
        raise HTTPException(
            503,
            "FEDDY search is temporarily unavailable. Please try again."
        )

