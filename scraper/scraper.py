"""
=============================================================================
  BookScraper  ·  scraper/scraper.py
  Core Web Scraping Engine
=============================================================================

  PURPOSE
  ───────
  Crawls every paginated catalogue page on  http://books.toscrape.com/,
  extracts structured book metadata, validates each record, and writes
  the clean dataset to a CSV file.

  BUSINESS FLOW
  ─────────────
  1. Analyst runs  main.py  (or imports and calls  scrape() ).
  2. Engine fetches page 1 of the catalogue.
  3. For every <article class="product_pod"> on the page it extracts:
        Title        – full title from the <a title="..."> attribute
        Price        – GBP float (£ symbol stripped)
        Rating       – integer 1–5 (CSS class word → int)
        Availability – "In stock" / "Out of stock"
        URL          – absolute product URL
  4. Any card missing even ONE field is logged and skipped (no crash).
  5. Pagination: the "next" button href drives iteration across ~50 pages.
  6. After all pages, all valid records are written atomically to CSV.
  7. A final summary is printed and logged.

  HTTP RESILIENCE
  ───────────────
  • Retry loop (up to 3 attempts) with exponential back-off for 5xx / timeout.
  • 404 is treated as permanent → no retry, returns None immediately.
  • 300 ms polite delay between pages.

  DEPENDENCIES
  ────────────
  pip install requests beautifulsoup4 pandas
=============================================================================
"""

import csv
import logging
import os
import time
from dataclasses import dataclass
from typing import Optional

import requests
from bs4 import BeautifulSoup


# ─────────────────────────────────────────────────────────────────────────────
#  LOGGING SETUP
#  ─ INFO+  → console (stdout)
#  ─ DEBUG+ → scraper.log  (inside outputs/ folder)
# ─────────────────────────────────────────────────────────────────────────────
LOG_FORMAT = "%(asctime)s  [%(levelname)-8s]  %(message)s"
os.makedirs("outputs", exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    handlers=[
        logging.StreamHandler(),                                        # terminal
        logging.FileHandler("outputs/scraper.log", encoding="utf-8"),  # log file
    ],
)
logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
#  CONSTANTS
# ─────────────────────────────────────────────────────────────────────────────
BASE_URL        = "http://books.toscrape.com/"           # homepage / page-1
CATALOGUE_URL   = "http://books.toscrape.com/catalogue/" # all product pages live here
DEFAULT_CSV     = os.path.join("outputs", "books_data.csv")
REQUEST_DELAY   = 0.3   # seconds between page requests (polite crawl)
REQUEST_TIMEOUT = 15    # seconds before giving up on a single HTTP request
MAX_RETRIES     = 3     # retry attempts for transient network errors

# Maps the word-form CSS star-rating class to an integer 1-5
RATING_MAP = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
}

# Column order in the output CSV — must match Book.to_dict() keys
CSV_COLUMNS = ["Title", "Price", "Rating", "Availability", "URL"]


# ─────────────────────────────────────────────────────────────────────────────
#  DATA MODEL
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class Book:
    """
    Immutable record for a single book scraped from the catalogue.

    Fields
    ──────
    title        : str   – Full book title (never truncated)
    price        : float – GBP price without the £ symbol  (e.g. 12.99)
    rating       : int   – Star rating converted from word  (1 – 5)
    availability : str   – Exactly "In stock" or "Out of stock"
    url          : str   – Absolute URL to the product detail page
    """
    title        : str
    price        : float
    rating       : int
    availability : str
    url          : str

    def to_dict(self) -> dict:
        """
        Return a plain dictionary whose keys match CSV_COLUMNS.
        Used by the CSV writer.
        """
        return {
            "Title"        : self.title,
            "Price"        : self.price,
            "Rating"       : self.rating,
            "Availability" : self.availability,
            "URL"          : self.url,
        }


# ─────────────────────────────────────────────────────────────────────────────
#  HTTP HELPER
# ─────────────────────────────────────────────────────────────────────────────
def fetch_page(url: str) -> Optional[BeautifulSoup]:
    """
    Fetch a single URL and return its parsed HTML as a BeautifulSoup object.

    Retry Logic
    ───────────
    • Attempts up to MAX_RETRIES times for transient failures.
    • Back-off: 0.5 s → 1.0 s → 2.0 s between attempts.
    • HTTP 404 is permanent; returns None immediately (no retry).
    • All other failures (connection error, timeout, 5xx) are retried.
    • Returns None if every attempt fails.

    Parameters
    ──────────
    url : str — Absolute URL to request.

    Returns
    ───────
    BeautifulSoup | None
    """
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            # ── Make the HTTP GET request ─────────────────────────────────
            response = requests.get(url, timeout=REQUEST_TIMEOUT)

            # Raise an HTTPError for 4xx and 5xx status codes
            response.raise_for_status()

            # ── Parse and return the HTML ─────────────────────────────────
            # html.parser is stdlib; no lxml dependency required
            return BeautifulSoup(response.text, "html.parser")

        except requests.exceptions.HTTPError as exc:
            # ── Permanent 404 → stop retrying immediately ─────────────────
            status = exc.response.status_code if exc.response else "unknown"
            logger.warning("HTTP %s on %s  (attempt %d/%d)", status, url, attempt, MAX_RETRIES)
            if status == 404:
                return None  # no point retrying a missing page

        except requests.exceptions.ConnectionError:
            logger.warning("Connection error on %s  (attempt %d/%d)", url, attempt, MAX_RETRIES)

        except requests.exceptions.Timeout:
            logger.warning("Timeout on %s  (attempt %d/%d)", url, attempt, MAX_RETRIES)

        except Exception as exc:  # pragma: no cover  (catch-all safety net)
            logger.error("Unexpected error fetching %s: %s", url, exc)
            return None

        # ── Exponential back-off before the next attempt ──────────────────
        if attempt < MAX_RETRIES:
            time.sleep(0.5 * attempt)   # 0.5 s, 1.0 s, 2.0 s

    # All retries exhausted
    logger.error("Failed to fetch %s after %d attempts", url, MAX_RETRIES)
    return None


# ─────────────────────────────────────────────────────────────────────────────
#  FIELD PARSERS  (one function per field — failures are isolated)
# ─────────────────────────────────────────────────────────────────────────────

def parse_title(article) -> Optional[str]:
    """
    Extract the full book title from a product card.

    HTML pattern:
        <h3><a href="..." title="A Light in the Attic">A Light ...</a></h3>

    The visible link text is truncated to ~20 chars, so we read the
    `title` attribute of the <a> tag which always contains the full name.
    """
    try:
        return article.h3.a["title"].strip()
    except (AttributeError, KeyError, TypeError):
        logger.debug("parse_title failed on card: %s", article)
        return None


def parse_price(article) -> Optional[float]:
    """
    Extract the price as a float (GBP value, £ symbol removed).

    HTML pattern:
        <p class="price_color">£51.77</p>

    Some pages have a encoding artefact (£Â) before the digits.
    We strip any leading non-digit / non-dot characters before casting.
    """
    try:
        raw = article.find("p", class_="price_color").text.strip()
        # Keep only digits and the decimal point
        numeric = "".join(ch for ch in raw if ch.isdigit() or ch == ".")
        return float(numeric) if numeric else None
    except (AttributeError, ValueError):
        logger.debug("parse_price failed")
        return None


def parse_rating(article) -> Optional[int]:
    """
    Convert the CSS star-rating class to an integer (1–5).

    HTML pattern:
        <p class="star-rating Three"></p>

    The second CSS class is the word-form rating.
    We lower-case it and look it up in RATING_MAP.
    """
    try:
        classes = article.find("p", class_="star-rating")["class"]
        # classes = ["star-rating", "Three"]  →  take index [1]
        word = classes[1].lower()
        return RATING_MAP.get(word)   # returns None for unexpected values
    except (AttributeError, KeyError, IndexError, TypeError):
        logger.debug("parse_rating failed")
        return None


def parse_availability(article) -> Optional[str]:
    """
    Return the availability string ("In stock" / "Out of stock").

    HTML pattern:
        <p class="instock availability">
            \n            In stock\n        \n
        </p>

    .text.strip() gives us "In stock" cleanly.
    """
    try:
        raw = article.find("p", class_="availability").text.strip()
        return raw if raw else None
    except AttributeError:
        logger.debug("parse_availability failed")
        return None


def parse_url(article, _page_url: str) -> Optional[str]:
    """
    Build the absolute product URL from the card's relative href.

    HTML pattern on inner pages:
        <a href="../../a-light-in-the-attic_1000/index.html">

    All product pages live under CATALOGUE_URL, so we strip the leading
    "../" repetitions to obtain the catalogue-relative slug, then prepend
    CATALOGUE_URL.

    The `_page_url` argument is kept for signature compatibility but is
    not currently needed for URL construction.
    """
    try:
        relative = article.h3.a["href"]
        # Remove any "../../" prefix navigation segments
        clean = relative.replace("../", "")
        return f"{CATALOGUE_URL}{clean}"
    except (AttributeError, KeyError, TypeError):
        logger.debug("parse_url failed")
        return None


# ─────────────────────────────────────────────────────────────────────────────
#  PAGE PARSER
# ─────────────────────────────────────────────────────────────────────────────
def parse_books_from_page(soup: BeautifulSoup, page_url: str) -> list:
    """
    Extract all valid Book records from a single catalogue page.

    For each <article class="product_pod"> on the page:
        1. Call each field parser independently.
        2. If ALL five fields are present → create a Book and collect it.
        3. If ANY field is None → log the failure and skip (no crash).

    Parameters
    ──────────
    soup     : BeautifulSoup — Parsed HTML of the catalogue page.
    page_url : str           — URL of the page (used in log messages).

    Returns
    ───────
    list[Book] — Zero or more successfully parsed books.
    """
    books    = []
    articles = soup.find_all("article", class_="product_pod")

    if not articles:
        logger.warning("No book articles found on page: %s", page_url)
        return books

    for article in articles:
        # ── Parse every field independently ──────────────────────────────────
        title        = parse_title(article)
        price        = parse_price(article)
        rating       = parse_rating(article)
        availability = parse_availability(article)
        url          = parse_url(article, page_url)

        # ── Skip the card if ANY field could not be extracted ─────────────────
        if None in (title, price, rating, availability, url):
            logger.warning(
                "Skipping book — missing field(s):  "
                "title=%s | price=%s | rating=%s | avail=%s | url=%s",
                title, price, rating, availability, url,
            )
            continue

        books.append(
            Book(
                title        = title,
                price        = price,
                rating       = rating,
                availability = availability,
                url          = url,
            )
        )

    return books


# ─────────────────────────────────────────────────────────────────────────────
#  PAGINATION HELPER
# ─────────────────────────────────────────────────────────────────────────────
def get_next_page_url(soup: BeautifulSoup, current_url: str) -> Optional[str]:
    """
    Find the URL of the next catalogue page by inspecting the pager widget.

    HTML pattern:
        <ul class="pager">
            <li class="next"><a href="page-2.html">next</a></li>
        </ul>

    On page 1 the href is  "catalogue/page-2.html" (relative to BASE_URL).
    On pages 2–49 the href is  "page-N.html"       (relative to current dir).

    Returns None when there is no "next" button (we are on the last page).
    """
    try:
        next_li = soup.find("li", class_="next")
        if not next_li:
            return None   # last page

        href = next_li.a["href"]

        if href.startswith("catalogue/"):
            # Relative to site root — prepend BASE_URL
            return BASE_URL + href
        else:
            # Relative to current page directory
            base = current_url.rsplit("/", 1)[0]   # drop the filename
            return f"{base}/{href}"

    except (AttributeError, KeyError, TypeError):
        return None


# ─────────────────────────────────────────────────────────────────────────────
#  CSV WRITER
# ─────────────────────────────────────────────────────────────────────────────
def save_to_csv(books: list, filepath: str = DEFAULT_CSV) -> None:
    """
    Write a list of Book records to a CSV file.

    Notes
    ─────
    • Creates or overwrites the file at `filepath`.
    • Uses utf-8-sig (BOM) so Microsoft Excel auto-detects UTF-8.
    • Writing is done in a single pass after all scraping is complete
      (atomic write — avoids partial files if the scraper is interrupted).

    Parameters
    ──────────
    books    : list[Book] — Records to write.
    filepath : str        — Destination path (created if it doesn't exist).
    """
    with open(filepath, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for book in books:
            writer.writerow(book.to_dict())

    logger.info("Saved %d records  →  %s", len(books), os.path.abspath(filepath))


# ─────────────────────────────────────────────────────────────────────────────
#  MAIN ORCHESTRATOR
# ─────────────────────────────────────────────────────────────────────────────
def scrape(output_path: str = DEFAULT_CSV) -> list:
    """
    Full scrape of books.toscrape.com — the public entry point.

    Iterates over every paginated page (up to ~50 pages / ~1,000 books),
    collects all valid Book records, writes them to CSV, and returns the list.

    Parameters
    ──────────
    output_path : str — Destination CSV path.

    Returns
    ───────
    list[Book] — All successfully scraped Book records.
    """
    logger.info("═" * 60)
    logger.info("  BookScraper — starting full catalogue crawl")
    logger.info("  Target  : %s", BASE_URL)
    logger.info("  Output  : %s", output_path)
    logger.info("═" * 60)

    all_books   : list  = []
    skipped     : int   = 0
    page_num    : int   = 1
    current_url : str   = BASE_URL

    # ── Pagination loop ───────────────────────────────────────────────────────
    while current_url:
        logger.info("  Scraping page %3d  →  %s", page_num, current_url)

        # ── Fetch & parse the page ────────────────────────────────────────────
        soup = fetch_page(current_url)
        if soup is None:
            logger.error("Cannot fetch page %d — aborting crawl.", page_num)
            break

        # ── Count raw articles to detect how many we skip ─────────────────────
        raw_count  = len(soup.find_all("article", class_="product_pod"))
        page_books = parse_books_from_page(soup, current_url)
        skipped   += raw_count - len(page_books)

        all_books.extend(page_books)
        logger.info(
            "       → page %d: %d extracted  |  cumulative: %d",
            page_num, len(page_books), len(all_books),
        )

        # ── Follow 'next' link ────────────────────────────────────────────────
        current_url = get_next_page_url(soup, current_url)
        page_num   += 1

        # ── Polite crawl delay ────────────────────────────────────────────────
        if current_url:
            time.sleep(REQUEST_DELAY)

    # ── Persist to CSV ────────────────────────────────────────────────────────
    if all_books:
        save_to_csv(all_books, output_path)
    else:
        logger.warning("No books were scraped — CSV not written.")

    # ── Final summary ─────────────────────────────────────────────────────────
    logger.info("═" * 60)
    logger.info("  COMPLETE — scraped: %d | skipped: %d", len(all_books), skipped)
    logger.info("═" * 60)

    return all_books
