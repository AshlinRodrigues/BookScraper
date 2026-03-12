

import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from scraper.scraper import scrape

if __name__ == "__main__":
    
    output_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join("outputs", "books_data.csv")

    # Make sure the output directory exists
    os.makedirs(os.path.dirname(output_path), exist_ok=True)


    books = scrape(output_path=output_path)

    
    print("\n" + "═" * 55)
    print(f"  ✔  Scrape complete!")
    print(f"  📚  {len(books)} books extracted")
    print(f"  💾  Saved → {os.path.abspath(output_path)}")
    print("═" * 55)
