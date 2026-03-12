#  BookScraper

A production-grade Python web scraper for **books.toscrape.com** — extracts ~1,000 books across 50 pages, validates the data, and saves it to CSV. 

---

## Project Structure

```
bookscraper/
│
├── scraper/
│   ├── __init__.py
│   └── scraper.py          ← Core scraping engine (fetch · parse · save)
│
├── tests/
│   ├── __init__.py
│   └── test_scraper.py     ← 5 acceptance test cases · 23 assertions
│
├── frontend/
│   └── dashboard.html      ← Analytics dashboard (open in browser)
│
├── docs/
│   └── README.md           ← This file
│
├── outputs/                ← Created automatically at runtime
│   ├── books_data.csv      ← Scraped data (generated)
│   └── scraper.log         ← Run log (generated)
│
├── main.py                 ← Entry point — run this to start scraping
├── requirements.txt        ← Python dependencies
├── .gitignore
└── .vscode/
    ├── settings.json
    └── launch.json
```

---

## Quick Start

### 1. open the project

``` 
# Open the folder in VSCode
code bookscraper/
```

### 2. Create a virtual environment

Open the VSCode terminal (`Ctrl+`` `) and run:

```
# Windows
cd bookscraper 
python -m venv venv
venv\Scripts\activate


```

### 3. Install dependencies

``` 
pip install -r requirements.txt
```


### 4. Run the scraper

``` 
# From the project root
python main.py
```



The scraped data is saved to `outputs/books_data.csv`.

### 5. Run the tests

``` 
python -m pytest tests/ -v
```



### 6. Open the dashboard

Open `frontend/dashboard.html` in any browser — no server needed.

---

## Data Extracted

| Column | Type | Description |
|--------|------|-------------|
| Title | string | Full book title |
| Price | float | GBP price (£ stripped) |
| Rating | integer | Stars 1–5 |
| Availability | string | "In stock" / "Out of stock" |
| URL | string | Absolute product page URL |

---

## Test Cases

| ID | Name | Assertions |
|----|------|-----------|
| TC-01 | Verify CSV File Download | 3 |
| TC-02 | Verify CSV Content Extraction | 3 |
| TC-03 | Validate File Type and Format | 4 |
| TC-04 | Validate Data Structure | 6 |
| TC-05 | Handle Missing / Invalid Data | 7 |
| **Total** | | **23** |

---

## Error Handling

| Scenario | Behaviour |
|----------|-----------|
| Missing field in a book card | Book skipped · WARNING logged · crawl continues |
| HTTP 404 | Returns `None` immediately (no retry) |
| HTTP 5xx / Timeout | Retried up to 3× with back-off (0.5 s → 1 s → 2 s) |
| All retries exhausted | ERROR logged · pagination stops gracefully |

---

## Architecture

```
main.py
  └── scrape()                    ← orchestrator
        ├── fetch_page()          ← HTTP GET with retry + back-off
        ├── parse_books_from_page()
        │     ├── parse_title()
        │     ├── parse_price()
        │     ├── parse_rating()
        │     ├── parse_availability()
        │     └── parse_url()
        ├── get_next_page_url()   ← pagination detector
        └── save_to_csv()         ← atomic CSV write
```

---

## Business Flow

```
Analyst
  │
  ▼
python main.py
  │
  ├──► Fetch page 1 ──► parse 20 cards/page ──► validate fields
  │         ↓ (300 ms delay)
  ├──► Fetch page 2 ──► ...
  │         ↓
  ...
  ├──► Fetch page 50 ──► no 'next' link → stop
  │
  ├──► Write outputs/books_data.csv
  │
  └──► Open frontend/dashboard.html ──► analyse & visualise
```

---

