 
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from ddgs import DDGS
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin, urldefrag
import requests
import ipaddress
import socket
import re
import logging

app = FastAPI(title="FEDDY University PDF Finder")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("feddy")

HEADERS = {
    "User-Agent": "FEDDY-Paper-Finder/1.0"
}

MAX_PAGES_TO_CHECK = 6
MAX_PDF_LINKS_TO_CHECK = 12
TIMEOUT = 8


class SearchRequest(BaseModel):
    prompt: str


@app.get("/")
def home():
    with open("index.html", encoding="utf-8") as file:
        return HTMLResponse(file.read())


@app.get("/health")
def health():
    return {"status": "FEDDY is online"}


def clean_text(value):
    return re.sub(r"\s+", " ", value or "").strip()


def safe_public_url(url):
    """Allow only public HTTP/HTTPS destinations."""
    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            return False

        if not parsed.hostname or parsed.username or parsed.password:
            return False

        host = parsed.hostname.lower()

        if host == "localhost" or host.endswith(".localhost"):
            return False

        addresses = socket.getaddrinfo(
            host, None, type=socket.SOCK_STREAM
        )

        if not addresses:
            return False

        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])

            if not ip.is_global:
                return False

        return True

    except Exception:
        return False


def safe_get(url, pdf_check=False):
    """Follow a limited number of redirects and check every destination."""
    current_url = url

    for _ in range(5):
        if not safe_public_url(current_url):
            return None

        try:
            headers = dict(HEADERS)

            if pdf_check:
                headers["Range"] = "bytes=0-1023"

            response = requests.get(
                current_url,
                headers=headers,
                timeout=TIMEOUT,
                stream=True,
                allow_redirects=False
            )

            if response.is_redirect:
                location = response.headers.get("Location")
                response.close()

                if not location:
                    return None

                current_url = urljoin(current_url, location)
                continue

            return response, current_url

        except requests.RequestException:
            return None

    return None


def verify_pdf(url):
    """Check PDF headers and the actual PDF file signature."""
    result = safe_get(url, pdf_check=True)

    if not result:
        return None

    response, final_url = result

    try:
        if response.status_code not in (200, 206):
            return None

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        first_bytes = response.raw.read(1024)

        is_pdf = (
            "application/pdf" in content_type
            or first_bytes.startswith(b"%PDF-")
        )

        if not is_pdf or not first_bytes.startswith(b"%PDF-"):
            return None

        return {
            "title": "Verified PDF document",
            "url": final_url,
            "type": "Verified PDF",
            "verified": True
        }

    except Exception:
        return None

    finally:
        response.close()


def extract_pdf_links(page_url):
    """Find PDF links on an accessible public webpage."""
    result = safe_get(page_url)

    if not result:
        return []

    response, final_url = result
    links = []

    try:
        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if "text/html" not in content_type:
            return []

        html = response.text[:1000000]
        soup = BeautifulSoup(html, "html.parser")

        for anchor in soup.find_all("a", href=True):
            link = urljoin(final_url, anchor["href"])
            link = urldefrag(link).url

            if urlparse(link).path.lower().endswith(".pdf"):
                links.append({
                    "title": clean_text(anchor.get_text())
                             or "Question paper PDF",
                    "url": link,
                    "type": "PDF link found on website"
                })

        # Also look for PDF URLs written directly in page text.
        for match in re.findall(
            r'https?://[^\s"<>]+?\.pdf(?:\?[^\s"<>]*)?',
            html,
            flags=re.IGNORECASE
        ):
            links.append({
                "title": "PDF document",
                "url": match.rstrip(".,);"),
                "type": "PDF link found on website"
            })

        return links

    except Exception:
        return []

    finally:
        response.close()


def university_priority(url):
    host = (urlparse(url).hostname or "").lower()

    if host.endswith(".ac.in") or host.endswith(".edu.in"):
        return 0

    if host.endswith(".edu") or host.endswith(".ac.uk"):
        return 1

    return 2


def search_web(question):
    queries = [
        f'"{question}" question paper filetype:pdf',
        f'"{question}" previous year university question paper',
        f'"{question}" question paper site:ac.in OR site:edu.in'
    ]

    found = {}
    errors = []

    with DDGS(timeout=20) as engine:
        for query in queries:
            try:
                results = engine.text(
                    query,
                    region="in-en",
                    max_results=8,
                    backend="auto"
                )

                for item in results or []:
                    url = item.get("href", "").strip()

                    if not url.startswith(("http://", "https://")):
                        continue

                    if url not in found:
                        found[url] = {
                            "title": clean_text(item.get("title")),
                            "url": url,
                            "description": clean_text(item.get("body"))
                        }

            except Exception as error:
                logger.warning(
                    "One search query failed: %s",
                    type(error).__name__
                )
                errors.append(type(error).__name__)

    return list(found.values()), errors


@app.post("/api/search")
def search(request: SearchRequest):

    question = clean_text(request.prompt)

    if not question:
        raise HTTPException(400, "Please enter a question.")

    if len(question) > 300:
        raise HTTPException(
            400, "Please keep your search under 300 characters."
        )

    try:
        websites, errors = search_web(question)

        if not websites and errors:
            raise HTTPException(
                503,
                "Search service is temporarily unavailable. Try again."
            )

        # Put university websites first.
        websites.sort(
            key=lambda item: university_priority(item["url"])
        )

        verified_pdfs = []
        website_sources = []
        seen_pdfs = set()

        # Check direct PDF candidates first.
        for item in websites:
            url = item["url"]

            if urlparse(url).path.lower().endswith(".pdf"):
                verified = verify_pdf(url)

                if verified and verified["url"] not in seen_pdfs:
                    verified["title"] = item["title"]
                    verified["description"] = item["description"]
                    verified_pdfs.append(verified)
                    seen_pdfs.add(verified["url"])

        # Visit a limited number of webpages to extract PDF links.
        pages_checked = 0
        links_checked = 0

        for item in websites:
            if pages_checked >= MAX_PAGES_TO_CHECK:
                break

            url = item["url"]

            if urlparse(url).path.lower().endswith(".pdf"):
                continue

            website_sources.append({
                **item,
                "type": "Website",
                "verified": False
            })

            pages_checked += 1
            extracted = extract_pdf_links(url)

            for candidate in extracted:
                if links_checked >= MAX_PDF_LINKS_TO_CHECK:
                    break

                links_checked += 1
                verified = verify_pdf(candidate["url"])

                if verified and verified["url"] not in seen_pdfs:
                    verified["title"] = candidate["title"]
                    verified["description"] = (
                        "Found on: " + item["title"]
                    )
                    verified_pdfs.append(verified)
                    seen_pdfs.add(verified["url"])

        # Maintain university-first ordering.
        verified_pdfs.sort(
            key=lambda item: university_priority(item["url"])
        )

        if verified_pdfs:
            answer = (
                f"Found {len(verified_pdfs)} verified PDF file(s). "
                "Check the subject, university, semester and year "
                "before using a paper."
            )

        elif website_sources:
            answer = (
                "No verified PDFs were found. "
                "Related university and educational websites "
                "are listed below."
            )

        else:
            answer = "No matching question-paper results found."

        # Keep the old frontend's sources field compatible.
        sources = verified_pdfs + website_sources

        return {
            "answer": answer,
            "pdf_count": len(verified_pdfs),
            "website_count": len(website_sources),
            "pdf_sources": verified_pdfs,
            "website_sources": website_sources,
            "sources": sources,
            "pages_checked": pages_checked,
            "pdf_links_checked": links_checked
        }

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("FEDDY search failed")

        raise HTTPException(
            503,
            "FEDDY search is temporarily unavailable. Please try again."
        )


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
                "pdf_links_checked": result["pdf_links_checked"]
            }

        answer, sources = general_search(question)

        return {
            "answer": answer,
            "sources": sources,
            "pdf_sources": [],
            "website_sources": [],
            "pdf_count": 0,
            "website_count": len(sources)
        }

    except Exception:
        logger.exception("FEDDY search failed")

        return {
            "answer": (
                "FEDDY encountered a temporary error. "
                "Please try again."
            ),
            "sources": [],
            "pdf_sources": [],
            "website_sources": [],
            "pdf_count": 0,
            "website_count": 0
        }

