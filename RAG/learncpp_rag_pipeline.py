"""
CRAFT - LearnCpp.com C++ RAG Pipeline (PF & OOP Only)
=====================================================
Step 1: Discover and scrape LearnCpp Programming Fundamentals (PF) and OOP content only.
Step 2: Save each page as a clean Markdown file.
Step 3: Create sentence-aware chunks without splitting code blocks.
Step 4: Embed chunks with sentence-transformers and store them in ChromaDB.
Step 5: Search the curriculum with similarity thresholding.

Usage:
    python learncpp_rag_pipeline.py
    python learncpp_rag_pipeline.py --query
    python learncpp_rag_pipeline.py --rescrape
    python learncpp_rag_pipeline.py --scrape-only

Install:
    pip install requests beautifulsoup4 chromadb sentence-transformers
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from collections import deque
from urllib.parse import urljoin, urlparse, urldefrag, parse_qs

import requests
from bs4 import BeautifulSoup, NavigableString, Tag

# -----------------------------------------------------------------------------
# CONFIGURATION
# -----------------------------------------------------------------------------

BASE_URL = "https://www.learncpp.com/"
SITE_INDEX_URL = urljoin(BASE_URL, "learn-cpp-site-index/")
OUTPUT_DIR = "learncpp_pf_oop_data"
CHROMA_DIR = "learncpp_pf_oop_chroma_db"
COLLECTION_NAME = "learncpp_pf_oop_curriculum"
EMBED_MODEL = "all-MiniLM-L6-v2"
CHUNK_SIZE = 500
CHUNK_OVERLAP = 80
SIMILARITY_THRESHOLD = 0.50
DEFAULT_N_RESULTS = 5
REQUEST_DELAY = 0.8
REQUEST_TIMEOUT = 25
MAX_PAGES = 1500

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

SITEMAP_CANDIDATES = [
    urljoin(BASE_URL, "wp-sitemap.xml"),
    urljoin(BASE_URL, "sitemap_index.xml"),
    urljoin(BASE_URL, "sitemap.xml"),
]

SKIP_PATH_PARTS = {
    "about", "contact", "privacy-policy", "donate", "leave-feedback",
    "report-an-issue", "site-search", "wp-admin", "wp-content", "wp-json",
    "feed", "author", "tag", "category", "page",
}
SKIP_QUERY_KEYS = {"replytocom", "share", "print"}
JUNK_SELECTORS = [
    "script", "style", "noscript", "nav", "footer", "iframe", "form",
    ".sharedaddy", ".jp-relatedposts", ".related-posts", ".comments-area",
    ".post-navigation", ".navigation", ".adsbygoogle", ".ad-container",
    ".ez-toc", ".table-of-contents", ".wp-block-buttons",
]

# Strictly PF and OOP chapters (includes Chapter 17: Arrays and Chapter O: Bit Manipulation)
PF_CHAPTERS = {"1", "2", "3", "4", "5", "8", "9", "11", "12", "13", "16", "17", "18", "19", "28"}
OOP_CHAPTERS = {"14", "15", "24", "25", "26", "27"}
ALLOWED_MODULES = {"PF", "OOP"}

SESSION = requests.Session()
SESSION.headers.update(HEADERS)


def clean_text(value: str) -> str:
    """Normalize whitespace while preserving paragraph boundaries."""
    value = value.replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"[ \t]+\n", "\n", value)
    value = re.sub(r"\n[ \t]+", "\n", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def normalize_url(url: str) -> str | None:
    """Keep canonical, same-site HTTP(S) URLs and remove fragments."""
    absolute, _fragment = urldefrag(urljoin(BASE_URL, url.strip()))
    parsed = urlparse(absolute)
    if parsed.scheme not in {"http", "https"}:
        return None
    if parsed.netloc.lower().removeprefix("www.") != "learncpp.com":
        return None
    if any(part.lower() in SKIP_PATH_PARTS for part in parsed.path.split("/") if part):
        return None
    if any(key.lower() in SKIP_QUERY_KEYS for key in parse_qs(parsed.query)):
        return None
    if parsed.path.lower().endswith(
        (".jpg", ".jpeg", ".png", ".gif", ".svg", ".pdf", ".zip", ".css", ".js")
    ):
        return None
    return absolute.rstrip("/") + "/"


def fetch_page(url: str) -> str:
    response = SESSION.get(url, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    if "text/html" not in response.headers.get("Content-Type", "text/html").lower():
        raise ValueError("The response is not an HTML page")
    response.encoding = response.apparent_encoding or "utf-8"
    return response.text


def sitemap_urls() -> set[str]:
    """Read WordPress or standard XML sitemaps when the site exposes them."""
    found: set[str] = set()
    visited: set[str] = set()
    queue = deque(SITEMAP_CANDIDATES)

    while queue and len(visited) < 30:
        sitemap = queue.popleft()
        if sitemap in visited:
            continue
        visited.add(sitemap)
        try:
            response = SESSION.get(sitemap, timeout=REQUEST_TIMEOUT)
            if response.status_code != 200 or not response.text.lstrip().startswith("<"):
                continue
            root = ET.fromstring(response.content)
            for loc in root.iter():
                if loc.tag.lower().endswith("loc") and loc.text:
                    candidate = loc.text.strip()
                    if candidate.lower().endswith(".xml"):
                        queue.append(candidate)
                    else:
                        normalized = normalize_url(candidate)
                        if normalized:
                            found.add(normalized)
        except (requests.RequestException, ET.ParseError, ValueError):
            continue
    return found


def discover_urls() -> list[str]:
    """Discover pages from the official tutorial index and available sitemaps."""
    print("\n[1/4] Discovering LearnCpp.com content URLs...\n")
    urls = sitemap_urls()
    print(f"  Sitemap discovery: {len(urls)} candidate page(s)")

    for seed in (BASE_URL, SITE_INDEX_URL):
        try:
            soup = BeautifulSoup(fetch_page(seed), "html.parser")
            for anchor in soup.find_all("a", href=True):
                normalized = normalize_url(anchor["href"])
                if normalized:
                    urls.add(normalized)
        except Exception as exc:
            print(f"  Warning: Could not read discovery page {seed}: {exc}")
        time.sleep(REQUEST_DELAY)

    urls.discard(BASE_URL.rstrip("/"))
    urls.discard(SITE_INDEX_URL.rstrip("/"))
    ordered = sorted(urls)
    if len(ordered) > MAX_PAGES:
        print(f"  Warning: Limiting {len(ordered)} candidates to {MAX_PAGES} pages.")
        ordered = ordered[:MAX_PAGES]
    print(f"  Total unique candidate URLs: {len(ordered)}\n")
    return ordered


def classify_page(title: str, url: str) -> tuple[str, str, str]:
    """Assign PF, OOP, or ADVANCED using string chapter matching on the title."""
    slug = urlparse(url).path.strip("/").split("/")[-1] or "home"
    title_and_url = f"{title} {url}".lower()

    # Match LearnCpp title prefix like "14.2 — Classes" or "O.1 — Bit flags"
    lesson_match = re.match(r"^\s*(\d{1,2}|O)\.\d+", title, re.IGNORECASE)
    chapter_match = lesson_match or re.search(r"\bchapter\s*(\d{1,2}|O)\b", title, re.IGNORECASE)

    if re.search(r"\b(appendix|standard library|language reference|compiler support)\b", title_and_url):
        module = "ADVANCED"
    elif chapter_match:
        chapter = chapter_match.group(1).upper()
        if chapter in PF_CHAPTERS:
            module = "PF"
        elif chapter in OOP_CHAPTERS:
            module = "OOP"
        else:
            module = "ADVANCED"
    elif re.search(
        r"\b(class|object-oriented|inheritance|polymorphism|encapsulation|constructor|destructor)\b",
        title,
        re.I,
    ):
        module = "OOP"
    else:
        module = "ADVANCED"

    kind = "lesson"
    if re.search(r"\b(summary|quiz)\b", title, re.I) or re.search(r"/quiz/?$", url, re.I):
        kind = "summary_quiz"
    elif re.search(r"\b(project|challenge|solution)\b", title, re.I):
        kind = "project_or_exercise"
    elif re.search(r"\bappendix\b", title_and_url):
        kind = "appendix"

    safe_slug = re.sub(r"[^a-z0-9]+", "_", slug.lower()).strip("_") or "page"
    #digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:8]
    #topic_id = f"{safe_slug}_{digest}"
    topic_id = safe_slug
    return module, kind, topic_id


def find_content_root(soup: BeautifulSoup) -> Tag | None:
    """Find the article body without accidentally selecting the site sidebar."""
    selectors = [
        "article .entry-content", ".entry-content", "article .post-content",
        ".post-content", "main article", "article", "main", "#content",
    ]
    for selector in selectors:
        node = soup.select_one(selector)
        if node and len(node.get_text(" ", strip=True)) > 150:
            return node
    return soup.body


def node_to_markdown(node: Tag) -> str:
    """Convert common article HTML elements into readable Markdown."""
    parts: list[str] = []

    for child in node.children:
        if isinstance(child, NavigableString):
            value = clean_text(str(child))
            if value:
                parts.append(value)
            continue
        if not isinstance(child, Tag):
            continue

        name = child.name.lower()
        if name in {"script", "style", "noscript", "nav", "footer", "iframe", "form"}:
            continue
        if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            level = int(name[1])
            parts.append(f"{'#' * level} {clean_text(child.get_text(' ', strip=True))}")
        elif name == "pre":
            code_node = child.find("code")
            code = (code_node or child).get_text("\n", strip=False).strip("\n")
            parts.append(f"```cpp\n{code}\n```")
        elif name in {"ul", "ol"}:
            items = []
            for index, li in enumerate(child.find_all("li", recursive=False), 1):
                prefix = f"{index}." if name == "ol" else "-"
                items.append(f"{prefix} {clean_text(li.get_text(' ', strip=True))}")
            if items:
                parts.append("\n".join(items))
        elif name == "blockquote":
            quote = clean_text(child.get_text(" ", strip=True))
            if quote:
                parts.append("\n".join(f"> {line}" for line in quote.splitlines()))
        elif name == "table":
            rows = []
            for tr in child.find_all("tr"):
                cells = [
                    clean_text(cell.get_text(" ", strip=True)).replace("|", "\\|")
                    for cell in tr.find_all(["th", "td"], recursive=False)
                ]
                if cells:
                    rows.append("| " + " | ".join(cells) + " |")
            if rows:
                if len(rows) > 1:
                    rows.insert(1, "| " + " | ".join(["---"] * (rows[0].count("|") - 1)) + " |")
                parts.append("\n".join(rows))
        elif name == "img":
            alt = clean_text(child.get("alt", ""))
            src = child.get("src") or child.get("data-src")
            if src and alt:
                parts.append(f"![{alt}]({urljoin(BASE_URL, src)})")
        elif name == "a":
            text = clean_text(child.get_text(" ", strip=True))
            href = child.get("href")
            if text and href and normalize_url(href):
                parts.append(f"[{text}]({urljoin(BASE_URL, href)})")
            elif text:
                parts.append(text)
        else:
            nested = node_to_markdown(child)
            if nested:
                parts.append(nested)

    return clean_text("\n\n".join(part for part in parts if part))


def extract_page(html: str, url: str) -> dict | None:
    soup = BeautifulSoup(html, "html.parser")
    root = find_content_root(soup)
    if root is None:
        return None

    root = BeautifulSoup(str(root), "html.parser")
    for selector in JUNK_SELECTORS:
        for element in root.select(selector):
            element.decompose()

    heading = root.find(["h1", "h2"])
    title = clean_text(heading.get_text(" ", strip=True)) if heading else ""
    if not title:
        title = clean_text(soup.title.get_text(" ", strip=True) if soup.title else urlparse(url).path)
        title = re.sub(r"\s*[-|].*Learn ?C\+\+.*$", "", title, flags=re.I).strip()
    if not title:
        title = urlparse(url).path.strip("/").split("/")[-1] or "LearnCpp Home"

    body = node_to_markdown(root)
    if len(body) < 120:
        return None

    module, kind, topic_id = classify_page(title, url)
    return {
        "id": topic_id,
        "module": module,
        "kind": kind,
        "title": title,
        "level": "beginner" if module == "PF" else "intermediate",
        "source_url": url,
        "char_count": len(body),
        "content": f"# {title}\n\nSource: {url}\n\n{body}",
    }


def scrape_all() -> list[dict]:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    for module in ALLOWED_MODULES:
        os.makedirs(os.path.join(OUTPUT_DIR, module), exist_ok=True)

    urls = discover_urls()
    corpus: list[dict] = []
    seen_ids: set[str] = set()
    errors: list[dict] = []
    skipped_out_of_scope = 0
    print("[2/4] Scraping and writing PF & OOP Markdown files...\n")

    for index, url in enumerate(urls, 1):
        print(f"  [{index:04d}/{len(urls):04d}] {url} ...", end=" ", flush=True)
        try:
            document = extract_page(fetch_page(url), url)
            if not document:
                print("SKIPPED (no substantial article content)")
            elif document["module"] not in ALLOWED_MODULES:
                skipped_out_of_scope += 1
                print("SKIPPED (out of PF/OOP scope)")
            else:
                base_id = document["id"]
                counter = 2
                while document["id"] in seen_ids:
                    document["id"] = f"{base_id}_{counter}"
                    counter += 1
                seen_ids.add(document["id"])

                folder = os.path.join(OUTPUT_DIR, document["module"])
                file_path = os.path.join(folder, f"{document['id']}.md")
                with open(file_path, "w", encoding="utf-8") as file:
                    file.write(document["content"] + "\n")
                document["file_path"] = file_path
                corpus.append(document)
                print(f"OK ({document['module']}/{document['kind']}, {document['char_count']:,} chars)")
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "unknown"
            errors.append({"url": url, "error": f"HTTP {status}"})
            print(f"FAILED (HTTP {status})")
        except Exception as exc:
            errors.append({"url": url, "error": str(exc)})
            print(f"FAILED ({exc})")
        time.sleep(REQUEST_DELAY)

    index_data = [{key: value for key, value in doc.items() if key != "content"} for doc in corpus]
    with open(os.path.join(OUTPUT_DIR, "corpus_index.json"), "w", encoding="utf-8") as file:
        json.dump(index_data, file, indent=2, ensure_ascii=False)
    with open(os.path.join(OUTPUT_DIR, "scrape_errors.json"), "w", encoding="utf-8") as file:
        json.dump(errors, file, indent=2, ensure_ascii=False)

    counts = {module: sum(1 for doc in corpus if doc["module"] == module) for module in sorted(ALLOWED_MODULES)}
    print("\nScraping summary:")
    for module, count in counts.items():
        print(f"  {module}: {count} page(s)")
    print(f"  Skipped (out-of-scope): {skipped_out_of_scope} page(s)")
    print(f"  Total saved: {len(corpus)} page(s) | Errors: {len(errors)}\n")
    return corpus


def load_corpus_from_disk() -> list[dict]:
    index_path = os.path.join(OUTPUT_DIR, "corpus_index.json")
    if not os.path.exists(index_path):
        return []
    with open(index_path, encoding="utf-8") as file:
        index_data = json.load(file)
    corpus = []
    for item in index_data:
        path = item.get("file_path")
        if not path or not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as file:
            content = file.read()
        corpus.append({**item, "content": content})
    return corpus


# -----------------------------------------------------------------------------
# SENTENCE-AWARE CHUNKING
# -----------------------------------------------------------------------------

ABBREVIATIONS = (
    "e.g.", "i.e.", "etc.", "vs.", "Mr.", "Mrs.", "Dr.", "Prof.",
    "Fig.", "No.", "St.", "U.S.", "C++.",
)


def split_sentences(paragraph: str) -> list[str]:
    """Split prose at sentence boundaries while protecting common abbreviations."""
    protected = paragraph
    placeholders: dict[str, str] = {}
    for index, abbreviation in enumerate(ABBREVIATIONS):
        token = f"__ABBR_{index}__"
        protected = re.sub(re.escape(abbreviation), token, protected, flags=re.IGNORECASE)
        placeholders[token] = abbreviation

    pieces = re.split(r'(?<=[.!?])\s+(?=[A-Z0-9\"\'“‘(\[])', protected)
    restored = []
    for piece in pieces:
        for token, abbreviation in placeholders.items():
            piece = piece.replace(token, abbreviation)
        piece = piece.strip()
        if piece:
            restored.append(piece)
    return restored or [paragraph.strip()]


def markdown_units(markdown: str) -> list[str]:
    """Keep fenced code blocks and Markdown structures as indivisible units."""
    lines = markdown.splitlines()
    units: list[str] = []
    buffer: list[str] = []
    in_fence = False

    def flush_prose() -> None:
        nonlocal buffer
        text = clean_text("\n".join(buffer))
        if text:
            for block in re.split(r"\n\s*\n", text):
                block = block.strip()
                if not block:
                    continue
                if block.startswith(("#", "- ", "* ", ">", "| ")) or re.match(r"\d+\. ", block):
                    units.append(block)
                else:
                    units.extend(split_sentences(block))
        buffer = []

    for line in lines:
        if line.lstrip().startswith("```"):
            if not in_fence:
                flush_prose()
                in_fence = True
                buffer = [line]
            else:
                buffer.append(line)
                units.append("\n".join(buffer).strip())
                buffer = []
                in_fence = False
        elif in_fence:
            buffer.append(line)
        elif not line.strip():
            flush_prose()
        else:
            buffer.append(line)
    if buffer:
        units.append("\n".join(buffer).strip() if in_fence else clean_text("\n".join(buffer)))
    return [unit for unit in units if unit]


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Build chunks from complete sentence/Markdown units; never truncate a unit."""
    units = markdown_units(text)
    chunks: list[str] = []
    current: list[str] = []
    current_length = 0

    for unit in units:
        separator_length = 2 if current else 0
        proposed = current_length + separator_length + len(unit)
        if current and proposed > chunk_size:
            chunks.append("\n\n".join(current))
            carry: list[str] = []
            carry_length = 0
            for previous in reversed(current):
                if carry_length + len(previous) + (2 if carry else 0) > overlap:
                    break
                carry.insert(0, previous)
                carry_length += len(previous) + (2 if len(carry) > 1 else 0)
            current = carry
            current_length = len("\n\n".join(current)) if current else 0

            if current and current_length + 2 + len(unit) <= chunk_size:
                current.append(unit)
                current_length += 2 + len(unit)
            else:
                if current:
                    chunks.append("\n\n".join(current))
                current = [unit]
                current_length = len(unit)
        else:
            current.append(unit)
            current_length = proposed

    if current:
        final_chunk = "\n\n".join(current)
        if not chunks or final_chunk != chunks[-1]:
            chunks.append(final_chunk)
    return chunks


def build_chunks(corpus: list[dict]) -> tuple[list[str], list[str], list[dict]]:
    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[dict] = []
    print("[3/4] Creating sentence-aware chunks...\n")

    for document in corpus:
        chunks = chunk_text(document["content"])
        for index, chunk in enumerate(chunks):
            ids.append(f"{document['id']}_chunk{index:04d}")
            documents.append(chunk)
            metadatas.append({
                "topic": document["id"],
                "module": document["module"],
                "kind": document.get("kind", "lesson"),
                "title": document["title"],
                "level": document["level"],
                "source_url": document["source_url"],
                "chunk_index": index,
                "total_chunks": len(chunks),
            })

    print(f"  Chunked {len(corpus)} pages into {len(ids)} chunks.\n")
    return ids, documents, metadatas


def export_chunks(ids: list[str], documents: list[str], metadatas: list[dict]) -> None:
    """Write chunks to JSONL so the corpus remains usable without ChromaDB."""
    path = os.path.join(OUTPUT_DIR, "chunks.jsonl")
    with open(path, "w", encoding="utf-8") as file:
        for chunk_id, document, metadata in zip(ids, documents, metadatas):
            file.write(
                json.dumps({"id": chunk_id, "text": document, "metadata": metadata}, ensure_ascii=False)
                + "\n"
            )
    print(f"  Exported standalone chunk file: {path}")


# -----------------------------------------------------------------------------
# CHROMADB STORAGE AND SEARCH
# -----------------------------------------------------------------------------


def get_collection(reset: bool = False):
    import chromadb
    from chromadb.utils import embedding_functions

    embedding_function = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name=EMBED_MODEL
    )
    client = chromadb.PersistentClient(path=CHROMA_DIR)
    if reset:
        try:
            client.delete_collection(COLLECTION_NAME)
            print(f"  Deleted existing collection '{COLLECTION_NAME}'.")
        except Exception:
            pass
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=embedding_function,
        metadata={"hnsw:space": "cosine"},
    )


def store_in_chromadb(corpus: list[dict], reset: bool = False) -> None:
    print("[4/4] Embedding and storing chunks in ChromaDB...\n")
    collection = get_collection(reset=reset)
    if collection.count() > 0 and not reset:
        print(f"  Collection already contains {collection.count()} chunks. Use --rescrape to rebuild.\n")
        return

    ids, documents, metadatas = build_chunks(corpus)
    export_chunks(ids, documents, metadatas)
    batch_size = 100
    for start in range(0, len(ids), batch_size):
        end = min(start + batch_size, len(ids))
        collection.upsert(
            ids=ids[start:end],
            documents=documents[start:end],
            metadatas=metadatas[start:end],
        )
        print(f"  Upserted batch {start // batch_size + 1} ({end}/{len(ids)} chunks)...")
    print(f"\n  ChromaDB now contains {collection.count()} chunks.\n")

def clean_excerpt(text: str, max_chars: int = 450) -> str:
    # text = re.sub(r"```[\s\S]*?```", "[code example]", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    snippet = text[:max_chars]
    boundary = max(snippet.rfind(". "), snippet.rfind("! "), snippet.rfind("? "))
    if boundary > max_chars // 2:
        return snippet[:boundary + 1]
    last_space = snippet.rfind(" ")
    return (snippet[:last_space] if last_space > 0 else snippet) + "..."

def query_db(query: str, n_results: int = DEFAULT_N_RESULTS, module_filter: str | None = None) -> None:
    collection = get_collection()
    total = collection.count()
    if total == 0:
        print("  Warning: ChromaDB is empty. Run the pipeline without --query first.")
        return

    where = {"module": module_filter} if module_filter else None
    results = collection.query(
        query_texts=[query],
        n_results=min(n_results + 2, total),
        where=where,
        include=["documents", "metadatas", "distances"],
    )
    docs = results["documents"][0]
    metas = results["metadatas"][0]
    distances = results["distances"][0]
    if not docs:
        print("  No matching documents found for this filter.")
        return

    print(f'\nQuery: "{query}"')
    if module_filter:
        print(f"Filter: module = {module_filter}")
    best_score = round(1 - distances[0], 4)
    if best_score < SIMILARITY_THRESHOLD:
        print(f"\n  [OUT OF SCOPE] Best similarity {best_score} is below threshold {SIMILARITY_THRESHOLD}.")
        print("  CRAFT strictly covers C++ PF & OOP curriculum only.\n")
        return

    passed = [
        (doc, meta, round(1 - distance, 4))
        for doc, meta, distance in zip(docs, metas, distances)
        if round(1 - distance, 4) >= SIMILARITY_THRESHOLD
    ][:n_results]
    print(f"Top {len(passed)} result(s):\n")
    for rank, (doc, meta, score) in enumerate(passed, 1):
        print(f"  -- Result #{rank} (Similarity: {score}) ----------------------")
        print(f"  Topic  : {meta['title']} [{meta['module']} / {meta.get('kind', 'lesson')}]")
        print(f"  Chunk  : {meta['chunk_index'] + 1} / {meta['total_chunks']}")
        print(f"  Excerpt: {clean_excerpt(doc)}\n")


def interactive_query() -> None:
    print("\nCRAFT - LearnCpp.com Curriculum RAG Query Mode (PF & OOP)")
    print("Commands:")
    print("  'pf <question>'  -> Search PF module only")
    print("  'oop <question>' -> Search OOP module only")
    print("  'quit'           -> Exit\n")
    while True:
        raw = input("Enter query: ").strip()
        if not raw or raw.lower() in {"quit", "exit"}:
            print("Exiting query mode.")
            break
        module = None
        for prefix, value in (("pf ", "PF"), ("oop ", "OOP")):
            if raw.lower().startswith(prefix):
                module, raw = value, raw[len(prefix):].strip()
                break
        if raw:
            query_db(raw, module_filter=module)


def main() -> None:
    parser = argparse.ArgumentParser(description="CRAFT LearnCpp.com C++ RAG Pipeline (PF & OOP)")
    parser.add_argument("--query", action="store_true", help="Enter interactive query mode")
    parser.add_argument("--rescrape", action="store_true", help="Force fresh scrape and rebuild ChromaDB")
    parser.add_argument("--scrape-only", action="store_true", help="Scrape Markdown and export chunks without modifying ChromaDB")
    args = parser.parse_args()

    if args.query:
        interactive_query()
        return

    if args.rescrape or not load_corpus_from_disk():
        corpus = scrape_all()
    else:
        corpus = load_corpus_from_disk()
        print(f"Loaded {len(corpus)} Markdown pages from disk (use --rescrape to refresh).\n")

    if not corpus:
        print("No pages were collected. Check the network, website availability, and scrape_errors.json.")
        return

    if args.scrape_only:
        ids, documents, metadatas = build_chunks(corpus)
        export_chunks(ids, documents, metadatas)
        print("Scraping and chunk export completed. ChromaDB was not modified.")
        return

    try:
        store_in_chromadb(corpus, reset=args.rescrape)
    except ImportError as exc:
        print(f"\nChromaDB dependencies are not installed: {exc}")
        print("Install them with: pip install chromadb sentence-transformers")
        print("Then run: python learncpp_rag_pipeline.py")
        return

    print("Pipeline ready. Run 'python learncpp_rag_pipeline.py --query' for interactive search.")


if __name__ == "__main__":
    main()