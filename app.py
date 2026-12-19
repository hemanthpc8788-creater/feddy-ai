
import logging
import re
import time
import socket
import ipaddress
from urllib.parse import urlparse, urljoin

import requests
from bs4 import BeautifulSoup
from ddgs import DDGS
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("FEDDY")

app = FastAPI(title="FEDDY AI Assistant")
@app.get("/feddy-icon-192.png")
def icon_192():
    return FileResponse("feddy-icon-192.png")

@app.get("/manifest.json")
def get_manifest():
    return {
        "id": "/",
        "name": "FEDDY AI",
        "short_name": "FEDDY",
        "description": "Your personal AI assistant",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#050505",
        "theme_color": "#050505",
        "icons": [
            {
                "src": "/feddy-icon-192.png",
                "sizes": "192x192",
                "type": "image/png"
            },
            {
                "src": "/feddy-icon-512.png",
                "sizes": "512x512",
                "type": "image/png"
            }
        ]
    }
        "orientation": "portrait",
        "background_color": "#050505",
        "theme_color": "#050505",
        "icons": [
            {
                "src": "/feddy-icon-192.png",
                "sizes": "192x192",
                "type": "image/png"
            },
            {
                "src": "/feddy-icon-512.png",
                "sizes": "512x512",
                "type": "image/png"
            }
        ]
    }
    }
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; FEDDY/3.4)"
}

TIMEOUT = 15
MAX_PAGE_SIZE = 500000


class SearchRequest(BaseModel):
    prompt: str


def clean_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def safe_public_url(url):
    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return False

        if not parsed.hostname:
            return False

        if parsed.username or parsed.password:
            return False

        host = parsed.hostname.lower()

        if host == "localhost":
            return False

        addresses = socket.getaddrinfo(
            host, None, type=socket.SOCK_STREAM
        )

        for item in addresses:
            ip = ipaddress.ip_address(item[4][0])

            if not ip.is_global:
                return False

        return True

    except Exception:
        return False


def safe_get(url):
    current_url = url

    for _ in range(4):
        if not safe_public_url(current_url):
            return None

        try:
            response = requests.get(
                current_url,
                headers=HEADERS,
                timeout=TIMEOUT,
                allow_redirects=False,
                stream=True
            )

            if response.is_redirect or response.is_permanent_redirect:
                location = response.headers.get("Location")
                response.close()

                if not location:
                    return None

                current_url = urljoin(current_url, location)
                continue

            if response.status_code != 200:
                response.close()
                return None

            content_type = response.headers.get(
                "Content-Type", ""
            ).lower()

            if "html" not in content_type and "text/" not in content_type:
                response.close()
                return None

            content = bytearray()

            for chunk in response.iter_content(8192):
                if not chunk:
                    continue

                remaining = MAX_PAGE_SIZE - len(content)
                content.extend(chunk[:remaining])

                if len(content) >= MAX_PAGE_SIZE:
                    break

            response.close()

            return bytes(content).decode(
                "utf-8", errors="replace"
            )

        except Exception as error:
            logger.warning("Website fetch failed: %s", error)
            return None

    return None


def verify_pdf(url):
    current_url = url

    for _ in range(4):
        if not safe_public_url(current_url):
            return False

        try:
            response = requests.get(
                current_url,
                headers=HEADERS,
                timeout=TIMEOUT,
                allow_redirects=False,
                stream=True
            )

            if response.is_redirect or response.is_permanent_redirect:
                location = response.headers.get("Location")
                response.close()

                if not location:
                    return False

                current_url = urljoin(current_url, location)
                continue

            if response.status_code not in (200, 206):
                response.close()
                return False

            signature = response.raw.read(8)
            response.close()

            return signature.startswith(b"%PDF-")

        except Exception as error:
            logger.warning("PDF verification failed: %s", error)
            return False

    return False


def search_web(query, max_results=8):
    for attempt in range(2):
        try:
            with DDGS(timeout=TIMEOUT) as search:
                results = search.text(
                    query,
                    region="in-en",
                    max_results=max_results
                )

            if results:
                return list(results)

        except Exception as error:
            logger.warning(
                "Search attempt %s failed: %s",
                attempt + 1,
                error
            )

            if attempt == 0:
                time.sleep(1)

    return []


def university_priority(url):
    host = (urlparse(url).hostname or "").lower()

    trusted = (".ac.in", ".edu.in", ".edu", ".ac.uk")

    return 0 if host.endswith(trusted) else 1


def extract_page_text(html):
    soup = BeautifulSoup(html, "html.parser")

    for tag in soup(["script", "style", "nav", "footer"]):
        tag.decompose()

    return clean_text(soup.get_text(" "))[:1800]


def extract_pdf_links(html, page_url):
    soup = BeautifulSoup(html, "html.parser")
    links = []

    for tag in soup.find_all("a", href=True):
        url = urljoin(page_url, tag["href"])

        if not safe_public_url(url):
            continue

        title = clean_text(tag.get_text()) or "PDF document"

        if urlparse(url).path.lower().endswith(".pdf"):
            links.append({
                "title": title,
                "url": url
            })

    return links


def find_pdfs(question):
    queries = [
        f'"{question}" question paper filetype:pdf',
        f'"{question}" previous year university question paper',
        f'"{question}" question paper site:ac.in OR site:edu.in'
    ]

    websites = {}
    pdfs = {}

    successful = 0
    failed = 0
    pages_checked = 0
    pdf_checks = 0

    for query in queries:
        results = search_web(query)

        if results:
            successful += 1
        else:
            failed += 1

        for item in results:
            url = item.get("href", "")

            if not safe_public_url(url):
                continue

            websites[url] = {
                "title": clean_text(item.get("title")) or "Website",
                "url": url
            }

    direct_pdfs = [
        item for item in websites.values()
        if urlparse(item["url"]).path.lower().endswith(".pdf")
    ]

    for item in direct_pdfs[:12]:
        pdf_checks += 1

        if verify_pdf(item["url"]):
            pdfs[item["url"]] = item

    pages = sorted(
        [
            item for item in websites.values()
            if not urlparse(item["url"]).path.lower().endswith(".pdf")
        ],
        key=lambda item: university_priority(item["url"])
    )

    for item in pages[:6]:
        html = safe_get(item["url"])

        if not html:
            continue

        pages_checked += 1

        for pdf in extract_pdf_links(html, item["url"]):
            if pdf_checks >= 20:
                break

            if pdf["url"] in pdfs:
                continue

            pdf_checks += 1

            if verify_pdf(pdf["url"]):
                pdfs[pdf["url"]] = pdf

    pdf_sources = sorted(
        pdfs.values(),
        key=lambda item: university_priority(item["url"])
    )

    website_sources = sorted(
        websites.values(),
        key=lambda item: university_priority(item["url"])
    )

    return {
        "pdf_sources": pdf_sources,
        "website_sources": website_sources,
        "successful_searches": successful,
        "failed_searches": failed,
        "pages_checked": pages_checked,
        "pdf_links_checked": pdf_checks
    }


def general_search(question):
    queries = [
        question,
        question + " explanation"
    ]

    results_by_url = {}

    for query in queries:
        results = search_web(query, max_results=6)

        for item in results:
            url = item.get("href", "")

            if not safe_public_url(url):
                continue

            if url not in results_by_url:
                results_by_url[url] = {
                    "title": clean_text(item.get("title")) or "Web result",
                    "url": url,
                    "snippet": clean_text(item.get("body", ""))
                }

    sources = list(results_by_url.values())

    sources.sort(
        key=lambda item: university_priority(item["url"])
    )

    answer_parts = []

    for source in sources[:5]:
        content = safe_get(source["url"])

        if content:
            extracted = extract_page_text(content)

            if extracted:
                source["snippet"] = extracted[:900]

        if source["snippet"]:
            answer_parts.append(
                source["title"] + ": " + source["snippet"]
            )

    if answer_parts:
        answer = (
            "Here is a summary of information found online:\n\n"
            + "\n\n".join(answer_parts)
            + "\n\nThese are source-based summaries. "
            "Check the links for complete information."
        )

    elif sources:
        answer = (
            "FEDDY found related websites, but could not "
            "retrieve readable information. Open the links."
        )

    else:
        answer = (
            "FEDDY could not find useful information. "
            "Please try a more specific question."
        )

    return answer, sources[:5]


@app.get("/", response_class=HTMLResponse)
def home():
    try:
        with open("index.html", "r", encoding="utf-8") as file:
            return file.read()

    except Exception:
        return "<h2>FEDDY is running.</h2>"


@app.get("/health")
def health():
    return {
        "status": "online",
        "app": "FEDDY",
        "version": "3.4"
    }


@app.post("/api/search")
def api_search(request: SearchRequest):
    question = clean_text(request.prompt)

    if not question:
        return {
            "answer": "Please enter a question.",
            "pdf_count": 0,
            "website_count": 0,
            "pdf_sources": [],
            "website_sources": [],
            "sources": []
        }

    try:
        paper_keywords = (
            "question paper",
            "previous year paper",
            "previous year question",
            "model question paper",
            "question paper pdf"
        )

        is_paper_search = any(
            keyword in question.lower()
            for keyword in paper_keywords
        )

        if is_paper_search:
            result = find_pdfs(question)

            pdf_sources = result["pdf_sources"]
            website_sources = result["website_sources"]

            if pdf_sources:
                answer = (
                    f"FEDDY found {len(pdf_sources)} PDF file(s). "
                    "Their PDF file signatures were checked. "
                    "Please confirm that each document matches "
                    "your requested subject and year."
                )

            elif result["successful_searches"] == 0:
                answer = (
                    "Web search is temporarily unavailable. "
                    "Please check your connection and retry."
                )

            elif website_sources:
                answer = (
                    "FEDDY found related websites, but could not "
                    "verify a direct PDF download."
                )

            else:
                answer = (
                    "No matching PDF or website was found. "
                    "Try a more specific subject, university, or year."
                )

            return {
                "answer": answer,
                "pdf_sources": pdf_sources,
                "website_sources": website_sources,
                "sources": pdf_sources + website_sources,
                "pdf_count": len(pdf_sources),
                "website_count": len(website_sources),
                "pages_checked": result["pages_checked"],
                "pdf_links_checked": result["pdf_links_checked"],
                "successful_searches": result["successful_searches"],
                "failed_searches": result["failed_searches"]
            }

        answer, sources = general_search(question)

        return {
            "answer": answer,
            "sources": sources,
            "pdf_sources": [],
            "website_sources": sources,
            "pdf_count": 0,
            "website_count": len(sources)
        }

    except Exception:
        logger.exception("FEDDY search failed")

        return {
            "answer": (
                "FEDDY encountered a temporary error. "
                "Please try again in a moment."
            ),
            "sources": [],
            "pdf_sources": [],
            "website_sources": [],
            "pdf_count": 0,
            "website_count": 0
        }
