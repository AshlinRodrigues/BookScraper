"""
=============================================================================
  BookScraper — Acceptance Test Suite
  tests/test_scraper.py
=============================================================================

  Five test cases covering the full acceptance criteria.

  TC-01  Verify CSV File Download        (3 assertions)
  TC-02  Verify CSV Content Extraction   (3 assertions)
  TC-03  Validate File Type and Format   (4 assertions)
  TC-04  Validate Data Structure         (6 assertions)
  TC-05  Handle Missing / Invalid Data   (7 assertions)
                                          ─────────────
                               Total    23 assertions

  Run all tests from the project root:
      python -m pytest tests/ -v
      python -m pytest tests/ -v --tb=short
      python tests/test_scraper.py          ← standalone (no pytest needed)

  Coverage report:
      python -m pytest tests/ --cov=scraper --cov-report=term-missing
=============================================================================
"""

import csv
import os
import sys
import unittest
import tempfile
from unittest.mock import MagicMock, patch

# ── Make sure the project root is importable ─────────────────────────────────
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from bs4 import BeautifulSoup

from scraper.scraper import (
    Book,
    CSV_COLUMNS,
    fetch_page,
    get_next_page_url,
    parse_availability,
    parse_books_from_page,
    parse_price,
    parse_rating,
    parse_title,
    parse_url,
    save_to_csv,
)


# ─────────────────────────────────────────────────────────────────────────────
#  SHARED TEST FIXTURES
# ─────────────────────────────────────────────────────────────────────────────

# A minimal page containing 3 articles:
#   article 0 — fully valid        → should be extracted
#   article 1 — price tag missing  → should be skipped
#   article 2 — fully valid        → should be extracted
SAMPLE_PAGE_HTML = """
<html><body>
<section>
  <ol class="row">

    <!-- ── Book 1: fully valid ─────────────────────────── -->
    <li>
      <article class="product_pod">
        <p class="star-rating Three"></p>
        <h3>
          <a href="../../a-light-in-the-attic_1000/index.html"
             title="A Light in the Attic">A Light ...</a>
        </h3>
        <div class="product_price">
          <p class="price_color">£51.77</p>
          <p class="instock availability"> In stock </p>
        </div>
      </article>
    </li>

    <!-- ── Book 2: price_color tag intentionally absent → skip ── -->
    <li>
      <article class="product_pod">
        <p class="star-rating One"></p>
        <h3>
          <a href="../../bad-book_999/index.html"
             title="Bad Book">Bad Book</a>
        </h3>
        <div class="product_price">
          <!-- price tag deliberately removed -->
          <p class="instock availability"> In stock </p>
        </div>
      </article>
    </li>

    <!-- ── Book 3: valid, Out of stock ─────────────────── -->
    <li>
      <article class="product_pod">
        <p class="star-rating Five"></p>
        <h3>
          <a href="../../great-book_500/index.html"
             title="Great Book">Great Book</a>
        </h3>
        <div class="product_price">
          <p class="price_color">£9.99</p>
          <p class="instock availability"> Out of stock </p>
        </div>
      </article>
    </li>

  </ol>
</section>

<!-- Pager with a next link (not the last page) -->
<ul class="pager">
  <li class="next"><a href="page-2.html">next</a></li>
</ul>
</body></html>
"""

# Three pre-built Book objects used for CSV round-trip tests
SAMPLE_BOOKS = [
    Book(
        title        = "A Light in the Attic",
        price        = 51.77,
        rating       = 3,
        availability = "In stock",
        url          = "http://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
    ),
    Book(
        title        = "The Grand Design",
        price        = 13.76,
        rating       = 4,
        availability = "In stock",
        url          = "http://books.toscrape.com/catalogue/the-grand-design_405/index.html",
    ),
    Book(
        title        = "Scott Pilgrim's Precious Little Life",
        price        = 5.49,
        rating       = 2,
        availability = "Out of stock",
        url          = "http://books.toscrape.com/catalogue/scott-pilgrim_987/index.html",
    ),
]


def make_soup(html: str) -> BeautifulSoup:
    """Helper — parse an HTML string into BeautifulSoup for use in tests."""
    return BeautifulSoup(html, "html.parser")


# ═════════════════════════════════════════════════════════════════════════════
#  TC-01 · Verify CSV File Download
#  ───────────────────────────────
#  Confirms that calling save_to_csv() physically creates a file on disk,
#  that the file is non-empty, and that the row count is correct.
# ═════════════════════════════════════════════════════════════════════════════
class TestCase01_CSVFileCreation(unittest.TestCase):
    """TC-01 — The CSV file must be created correctly on disk."""

    TMP = os.path.join(tempfile.gettempdir(), "tc01_books_data.csv")

    def setUp(self):
        """Remove any leftover file before each test method."""
        if os.path.exists(self.TMP):
            os.remove(self.TMP)

    def tearDown(self):
        """Clean up the temp file after each test method."""
        if os.path.exists(self.TMP):
            os.remove(self.TMP)

    # ── Test 1 of 3 ──────────────────────────────────────────────────────────
    def test_csv_file_is_created(self):
        """
        The file must exist on disk after save_to_csv() is called.
        Verifies the 'download / export' step works end-to-end.
        """
        save_to_csv(SAMPLE_BOOKS, self.TMP)
        self.assertTrue(
            os.path.exists(self.TMP),
            msg=f"Expected file at {self.TMP} but it does not exist.",
        )

    # ── Test 2 of 3 ──────────────────────────────────────────────────────────
    def test_csv_file_is_not_empty(self):
        """
        The file must contain at least the header row (size > 0 bytes).
        """
        save_to_csv(SAMPLE_BOOKS, self.TMP)
        size = os.path.getsize(self.TMP)
        self.assertGreater(size, 0, msg="CSV file exists but is completely empty.")

    # ── Test 3 of 3 ──────────────────────────────────────────────────────────
    def test_csv_row_count_matches_input(self):
        """
        The number of data rows (header excluded) must equal len(SAMPLE_BOOKS).
        """
        save_to_csv(SAMPLE_BOOKS, self.TMP)
        with open(self.TMP, encoding="utf-8-sig") as fh:
            all_rows = list(csv.reader(fh))
        # rows[0]  = header
        # rows[1:] = data rows
        data_rows = len(all_rows) - 1
        self.assertEqual(
            data_rows,
            len(SAMPLE_BOOKS),
            msg=f"Expected {len(SAMPLE_BOOKS)} data rows, found {data_rows}.",
        )


# ═════════════════════════════════════════════════════════════════════════════
#  TC-02 · Verify CSV Content Extraction
#  ─────────────────────────────────────
#  Checks that data written to CSV can be read back and matches the original
#  Book objects (round-trip / data-integrity test).
# ═════════════════════════════════════════════════════════════════════════════
class TestCase02_CSVExtraction(unittest.TestCase):
    """TC-02 — Data must survive the write → read cycle unchanged."""

    TMP = os.path.join(tempfile.gettempdir(), "tc02_books_data.csv")

    def setUp(self):
        save_to_csv(SAMPLE_BOOKS, self.TMP)

    def tearDown(self):
        if os.path.exists(self.TMP):
            os.remove(self.TMP)

    # ── Test 1 of 3 ──────────────────────────────────────────────────────────
    def test_titles_round_trip(self):
        """All book titles must be identical after write + read."""
        with open(self.TMP, encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            titles = [row["Title"] for row in reader]
        expected = [b.title for b in SAMPLE_BOOKS]
        self.assertEqual(titles, expected, msg="Titles do not match after round-trip.")

    # ── Test 2 of 3 ──────────────────────────────────────────────────────────
    def test_prices_round_trip(self):
        """Prices read back from CSV must equal the original float values."""
        with open(self.TMP, encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            prices = [float(row["Price"]) for row in reader]
        expected = [b.price for b in SAMPLE_BOOKS]
        self.assertEqual(prices, expected, msg="Prices do not match after round-trip.")

    # ── Test 3 of 3 ──────────────────────────────────────────────────────────
    def test_ratings_round_trip(self):
        """Ratings read back as int must equal original integer values."""
        with open(self.TMP, encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            ratings = [int(row["Rating"]) for row in reader]
        expected = [b.rating for b in SAMPLE_BOOKS]
        self.assertEqual(ratings, expected, msg="Ratings do not match after round-trip.")


# ═════════════════════════════════════════════════════════════════════════════
#  TC-03 · Validate File Type and Format
#  ─────────────────────────────────────
#  Checks the file extension, presence of the header row,
#  correct column order, and parseable CSV structure.
# ═════════════════════════════════════════════════════════════════════════════
class TestCase03_FileTypeAndFormat(unittest.TestCase):
    """TC-03 — Output must be a valid .csv with correct headers."""

    TMP = os.path.join(tempfile.gettempdir(), "tc03_books_data.csv")

    def setUp(self):
        save_to_csv(SAMPLE_BOOKS, self.TMP)

    def tearDown(self):
        if os.path.exists(self.TMP):
            os.remove(self.TMP)

    # ── Test 1 of 4 ──────────────────────────────────────────────────────────
    def test_file_extension_is_csv(self):
        """The output filename must end with the .csv extension."""
        _, ext = os.path.splitext(self.TMP)
        self.assertEqual(ext.lower(), ".csv", msg=f"Expected .csv extension, got {ext!r}.")

    # ── Test 2 of 4 ──────────────────────────────────────────────────────────
    def test_header_row_is_present(self):
        """The first line of the file must contain column header names."""
        with open(self.TMP, encoding="utf-8-sig") as fh:
            first_line = fh.readline().strip()
        # Check that at least one expected column name appears in the header
        self.assertIn("Title", first_line, msg="'Title' column not found in header row.")
        self.assertIn("Price", first_line, msg="'Price' column not found in header row.")

    # ── Test 3 of 4 ──────────────────────────────────────────────────────────
    def test_correct_column_order(self):
        """
        Columns must appear in the order defined by CSV_COLUMNS:
            Title, Price, Rating, Availability, URL
        """
        with open(self.TMP, encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            actual = list(reader.fieldnames)
        self.assertEqual(
            actual,
            CSV_COLUMNS,
            msg=f"Column order mismatch.\n  Expected: {CSV_COLUMNS}\n  Actual  : {actual}",
        )

    # ── Test 4 of 4 ──────────────────────────────────────────────────────────
    def test_file_is_parseable_csv(self):
        """The file must be parseable by csv.reader without raising an error."""
        try:
            with open(self.TMP, encoding="utf-8-sig") as fh:
                rows = list(csv.reader(fh))
            self.assertGreater(len(rows), 0, msg="csv.reader returned 0 rows.")
        except csv.Error as exc:
            self.fail(f"csv.reader raised an error while parsing: {exc}")


# ═════════════════════════════════════════════════════════════════════════════
#  TC-04 · Validate Data Structure
#  ────────────────────────────────
#  Verifies that each parsed Book satisfies field-level type and value rules:
#   Title        → non-empty str
#   Price        → float > 0
#   Rating       → int in {1, 2, 3, 4, 5}
#   Availability → "In stock" or "Out of stock"
#   URL          → starts with "http"
#  Also checks that a card with a missing field is skipped (not included).
# ═════════════════════════════════════════════════════════════════════════════
class TestCase04_DataStructure(unittest.TestCase):
    """TC-04 — Each Book field must satisfy type and value constraints."""
    TMP = os.path.join(tempfile.gettempdir(), "tc04_books_data.csv")

    def _parse_sample(self):
        """Helper — run parse_books_from_page() on the shared sample HTML."""
        soup = make_soup(SAMPLE_PAGE_HTML)
        return parse_books_from_page(soup, "http://books.toscrape.com/")

    # ── Test 1 of 6 ──────────────────────────────────────────────────────────
    def test_titles_are_non_empty_strings(self):
        """Every title must be a non-empty string."""
        for b in self._parse_sample():
            self.assertIsInstance(b.title, str)
            self.assertGreater(len(b.title.strip()), 0, msg=f"Title is blank: {b!r}")

    # ── Test 2 of 6 ──────────────────────────────────────────────────────────
    def test_prices_are_positive_floats(self):
        """Every price must be a float greater than zero."""
        for b in self._parse_sample():
            self.assertIsInstance(b.price, float)
            self.assertGreater(b.price, 0.0, msg=f"Price ≤ 0: {b.price!r}")

    # ── Test 3 of 6 ──────────────────────────────────────────────────────────
    def test_ratings_are_integers_1_to_5(self):
        """Every rating must be an integer between 1 and 5 inclusive."""
        for b in self._parse_sample():
            self.assertIsInstance(b.rating, int)
            self.assertIn(
                b.rating,
                range(1, 6),
                msg=f"Rating {b.rating!r} is outside the valid range 1–5.",
            )

    # ── Test 4 of 6 ──────────────────────────────────────────────────────────
    def test_availability_is_valid_string(self):
        """Availability must be exactly 'In stock' or 'Out of stock'."""
        valid_values = {"In stock", "Out of stock"}
        for b in self._parse_sample():
            self.assertIn(
                b.availability,
                valid_values,
                msg=f"Unexpected availability value: {b.availability!r}",
            )

    # ── Test 5 of 6 ──────────────────────────────────────────────────────────
    def test_urls_are_absolute(self):
        """Every URL must be an absolute URL starting with 'http'."""
        for b in self._parse_sample():
            self.assertTrue(
                b.url.startswith("http"),
                msg=f"URL is not absolute: {b.url!r}",
            )

    # ── Test 6 of 6 ──────────────────────────────────────────────────────────
    def test_parser_skips_book_with_missing_price(self):
        """
        SAMPLE_PAGE_HTML contains 3 articles.
        Article [1] has no price_color tag → must be skipped.
        Expected: exactly 2 valid Books are returned.
        """
        books = self._parse_sample()
        self.assertEqual(
            len(books),
            2,
            msg=f"Expected 2 valid books (1 skipped), but got {len(books)}.",
        )


# ═════════════════════════════════════════════════════════════════════════════
#  TC-05 · Handle Missing / Invalid Data
#  ──────────────────────────────────────
#  Verifies that the scraper does NOT crash when it encounters edge cases:
#   • A page with zero articles
#   • A book card missing the title
#   • A book card missing the rating
#   • An HTTP 404 response
#   • A connection error (all retries exhausted)
#   • The last page (no 'next' link)
#   • save_to_csv() called with an empty list
# ═════════════════════════════════════════════════════════════════════════════
class TestCase05_ErrorHandling(unittest.TestCase):
    """TC-05 — Scraper must handle all error conditions without crashing."""
    tmp = os.path.join(tempfile.gettempdir(), "tc05_empty.csv")

    # ── Test 1 of 7 ──────────────────────────────────────────────────────────
    def test_empty_page_returns_empty_list(self):
        """
        A page with no <article class='product_pod'> elements must
        return an empty list (not raise an exception).
        """
        soup  = make_soup("<html><body><section></section></body></html>")
        books = parse_books_from_page(soup, "http://example.com/")
        self.assertEqual(books, [], msg="Expected [] for a page with no book articles.")

    # ── Test 2 of 7 ──────────────────────────────────────────────────────────
    def test_book_missing_title_is_skipped(self):
        """
        A card without an <h3> / title attribute must be skipped gracefully.
        """
        html = """
        <article class="product_pod">
          <!-- h3 / title deliberately absent -->
          <p class="star-rating Two"></p>
          <p class="price_color">£5.00</p>
          <p class="instock availability"> In stock </p>
        </article>"""
        soup  = make_soup(html)
        books = parse_books_from_page(soup, "http://example.com/")
        self.assertEqual(
            len(books), 0,
            msg="A book card with no title must be skipped (not collected).",
        )

    # ── Test 3 of 7 ──────────────────────────────────────────────────────────
    def test_book_missing_rating_is_skipped(self):
        """
        A card without a star-rating element must be skipped gracefully.
        """
        html = """
        <article class="product_pod">
          <h3><a href="x.html" title="Some Book">Some Book</a></h3>
          <!-- star-rating paragraph deliberately absent -->
          <p class="price_color">£5.00</p>
          <p class="instock availability"> In stock </p>
        </article>"""
        soup  = make_soup(html)
        books = parse_books_from_page(soup, "http://example.com/")
        self.assertEqual(
            len(books), 0,
            msg="A book card with no rating must be skipped (not collected).",
        )

    # ── Test 4 of 7 ──────────────────────────────────────────────────────────
    @patch("scraper.scraper.requests.get")
    def test_http_404_returns_none(self, mock_get):
        """
        fetch_page() must return None on a permanent HTTP 404 error
        and must NOT attempt further retries.
        """
        import requests as req_lib

        mock_response = MagicMock()
        mock_response.status_code = 404
        http_error = req_lib.exceptions.HTTPError(response=mock_response)
        mock_response.raise_for_status.side_effect = http_error
        mock_get.return_value = mock_response

        result = fetch_page("http://books.toscrape.com/catalogue/nonexistent/")

        self.assertIsNone(result, msg="fetch_page() must return None for HTTP 404.")
        # 404 should NOT be retried — only 1 call expected
        self.assertEqual(mock_get.call_count, 1, msg="404 should not trigger a retry.")

    # ── Test 5 of 7 ──────────────────────────────────────────────────────────
    @patch("scraper.scraper.requests.get")
    def test_connection_error_returns_none_after_retries(self, mock_get):
        """
        fetch_page() must return None after exhausting all MAX_RETRIES
        attempts when every attempt raises a ConnectionError.
        """
        import requests as req_lib

        mock_get.side_effect = req_lib.exceptions.ConnectionError("unreachable")

        result = fetch_page("http://books.toscrape.com/")

        self.assertIsNone(result, msg="fetch_page() must return None after all retries fail.")
        self.assertEqual(
            mock_get.call_count,
            3,  # MAX_RETRIES = 3
            msg=f"Expected 3 retry attempts, got {mock_get.call_count}.",
        )

    # ── Test 6 of 7 ──────────────────────────────────────────────────────────
    def test_last_page_returns_none_for_next_url(self):
        """
        get_next_page_url() must return None when there is no 'next' button
        in the pager (i.e. we are on the final page of the catalogue).
        """
        html   = "<html><body><ul class='pager'></ul></body></html>"
        soup   = make_soup(html)
        result = get_next_page_url(soup, "http://books.toscrape.com/catalogue/page-50.html")
        self.assertIsNone(
            result,
            msg="get_next_page_url() should return None on the last catalogue page.",
        )

    # ── Test 7 of 7 ──────────────────────────────────────────────────────────
    def test_save_empty_list_creates_header_only_csv(self):
        """
        Calling save_to_csv([]) must still write the header row so the
        output file is always a valid, parseable CSV.
        """
        tmp = tmp = os.path.join(tempfile.gettempdir(), "tc05_empty.csv")
        try:
            save_to_csv([], tmp)

            with open(tmp, encoding="utf-8-sig") as fh:
                rows = list(csv.reader(fh))

            self.assertEqual(
                len(rows), 1,
                msg="Expected exactly 1 row (the header) when saving an empty list.",
            )
            self.assertEqual(
                rows[0],
                CSV_COLUMNS,
                msg=f"Header row mismatch.\n  Expected: {CSV_COLUMNS}\n  Actual  : {rows[0]}",
            )
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)


# ─────────────────────────────────────────────────────────────────────────────
#  STANDALONE RUNNER  (python tests/test_scraper.py)
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("\n" + "═" * 65)
    print("  BookScraper — Acceptance Test Suite")
    print("  5 Test Cases  ·  23 Assertions")
    print("═" * 65 + "\n")

    loader = unittest.TestLoader()
    suite  = unittest.TestSuite()

    for tc in [
        TestCase01_CSVFileCreation,
        TestCase02_CSVExtraction,
        TestCase03_FileTypeAndFormat,
        TestCase04_DataStructure,
        TestCase05_ErrorHandling,
    ]:
        suite.addTests(loader.loadTestsFromTestCase(tc))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print("\n" + "═" * 65)
    status = "✓ ALL PASSED" if result.wasSuccessful() else "✗ SOME FAILED"
    print(f"  {status}  |  {result.testsRun} tests  |  "
          f"{len(result.failures)} failures  |  {len(result.errors)} errors")
    print("═" * 65 + "\n")

    sys.exit(0 if result.wasSuccessful() else 1)
