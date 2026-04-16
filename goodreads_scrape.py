"""
Goodreads authenticated scraper — genre -> books -> reviewers -> classify.
Uses Playwright with saved cookies from registered account.
Designed for slow, reliable background execution.
"""
import sys
import os
import json
import time
import random
import re
import csv
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from register_goodreads import GRSession

COOKIE_FILE = Path(__file__).parent / "goodreads_cookies.json"
ACCOUNT_FILE = Path(__file__).parent / "goodreads_account.json"
OUTPUT_CSV = Path(__file__).parent / "goodreads_cohort.csv"
PROGRESS_FILE = Path(__file__).parent / "scrape_progress.json"


class GoodreadsScraper:
    def __init__(self, headless=True):
        self.headless = headless
        self.session = None
        self.seen_reviewers = set()
        self.personas = []
        self._load_progress()

    def _load_progress(self):
        """Resume from previous run if progress file exists."""
        if PROGRESS_FILE.exists():
            with open(PROGRESS_FILE) as f:
                progress = json.load(f)
            self.seen_reviewers = set(progress.get("seen_reviewers", []))
            self.personas = progress.get("personas", [])
            print(f"  [resume] Loaded {len(self.seen_reviewers)} seen reviewers, {len(self.personas)} personas")

    def _save_progress(self):
        with open(PROGRESS_FILE, 'w') as f:
            json.dump({
                "seen_reviewers": list(self.seen_reviewers),
                "personas": self.personas,
            }, f)

    def _save_persona(self, persona):
        """Append a single persona to CSV."""
        is_new = not OUTPUT_CSV.exists()
        with open(OUTPUT_CSV, 'a', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=[
                'profile_url', 'review_count', 'total_read', 'hf_books',
                'hf_ratio', 'cohort', 'all_shelves'
            ])
            if is_new:
                writer.writeheader()
            writer.writerow(persona)

    def start(self):
        """Initialize browser session with cookies."""
        if not COOKIE_FILE.exists():
            raise FileNotFoundError(f"No cookies found at {COOKIE_FILE}. Register an account first.")

        self.session = GRSession(headless=self.headless)
        self.session.start()

        with open(COOKIE_FILE) as f:
            cookies = json.load(f)
        self.session.context.add_cookies(cookies)

        # Verify we're logged in
        self.session.page.goto('https://www.goodreads.com/', wait_until='domcontentloaded', timeout=30000)
        time.sleep(random.uniform(2, 4))
        if 'sign_in' in self.session.page.url.lower():
            raise RuntimeError("Cookies expired. Need to re-register/login.")
        print(f"  [auth] Logged in successfully. Page: {self.session.page.title()}")

    def close(self):
        if self.session:
            self.session.close()

    def slow_wait(self, min_s=3, max_s=7):
        """Human-like delay between actions."""
        time.sleep(random.uniform(min_s, max_s))

    # ─── Phase 0: Get books from genre ───

    def get_books_from_genre(self, genre_tag="historical-fiction", max_books=50):
        """Scrape top books from a Goodreads genre shelf page."""
        print(f"\n=== Phase 0: Finding Top Books for '{genre_tag}' ===")
        url = f"https://www.goodreads.com/shelf/show/{genre_tag}"
        self.session.page.goto(url, wait_until='domcontentloaded', timeout=30000)
        self.slow_wait(3, 6)

        book_urls = []
        book_links = self.session.page.query_selector_all('a.bookTitle')

        for link in book_links[:max_books]:
            href = link.get_attribute('href') or ''
            if href.startswith('/book/show/'):
                full_url = "https://www.goodreads.com" + href
                book_urls.append(full_url)
                print(f"  Found book: {link.inner_text().strip()[:80]}")

        print(f"  Total books found: {len(book_urls)}")
        return book_urls

    # ─── Phase 1: Extract reviewers from a book ───

    def extract_reviewers_from_book(self, book_url, max_pages=2):
        """Get unique reviewer URLs from a book's review pages."""
        reviewer_urls = set()

        for page_num in range(1, max_pages + 1):
            page_url = f"{book_url}?page={page_num}" if page_num > 1 else book_url
            print(f"  [book] Loading page {page_num}: {page_url[:80]}...")

            try:
                self.session.page.goto(page_url, wait_until='domcontentloaded', timeout=30000)
                self.slow_wait(3, 6)
            except Exception as e:
                print(f"  [!] Error loading page {page_num}: {e}")
                break

            # Find reviewer links
            user_links = self.session.page.query_selector_all('a[href*="/user/show/"]')
            for link in user_links:
                href = link.get_attribute('href') or ''
                if '/user/show/' in href:
                    # Normalize URL
                    if not href.startswith('http'):
                        href = "https://www.goodreads.com" + href
                    # Clean up URL — remove trailing name slug for dedup
                    # e.g. /user/show/12345-name -> keep full URL for now
                    reviewer_urls.add(href)

            new_count = len(reviewer_urls - self.seen_reviewers)
            print(f"  [book] Page {page_num}: {len(reviewer_urls)} reviewers ({new_count} new)")

        return reviewer_urls

    # ─── Phase 2: Profile & classify user ───

    def profile_and_classify_user(self, user_url, min_reviews=50, min_books_read=100):
        """Visit user profile, extract shelf data, classify into cohort."""
        try:
            self.session.page.goto(user_url, wait_until='domcontentloaded', timeout=30000)
            self.slow_wait(3, 6)
        except Exception as e:
            print(f"  [!] Error loading profile: {e}")
            return None

        content = self.session.page.content()
        title = self.session.page.title()

        # Extract review count from page content
        review_match = re.search(r'([\d,]+)\s+reviews?', content, re.IGNORECASE)
        review_count = int(review_match.group(1).replace(',', '')) if review_match else 0

        if review_count < min_reviews:
            return None

        # Extract shelf data from links
        shelf_links = self.session.page.query_selector_all('a[href*="shelf="]')
        shelf_data = {}
        for sl in shelf_links:
            href = sl.get_attribute('href') or ''
            shelf_match = re.search(r'shelf=([^&\s]+)', href)
            if shelf_match:
                shelf_name = shelf_match.group(1).lower()
                # Count is in the link text: "read (1764)"
                text = sl.inner_text().strip()
                count_match = re.search(r'\((\d+)\)', text)
                if count_match:
                    shelf_data[shelf_name] = int(count_match.group(1))

        total_read = shelf_data.get('read', 0)
        if total_read < min_books_read:
            return None

        hf_books = sum(c for s, c in shelf_data.items() if 'historical' in s)
        hf_ratio = hf_books / total_read if total_read > 0 else 0

        # Classification
        other_count = max(
            sum(c for s, c in shelf_data.items() if 'romance' in s),
            sum(c for s, c in shelf_data.items() if 'ya' in s or 'young-adult' in s)
        )
        other_ratio = other_count / total_read if total_read > 0 else 0

        if hf_ratio > 0.40:
            cohort = "Target: HF Power User"
        elif hf_ratio > 0.20 and other_ratio > 0.20 and abs(hf_ratio - other_ratio) < 0.15:
            cohort = "Control 2: Dual-Genre (HF + Other)"
        elif hf_ratio < 0.05:
            cohort = "Control 1: Prolific Non-HF"
        else:
            cohort = "Unclassified (Mixed)"

        persona = {
            'profile_url': user_url,
            'review_count': review_count,
            'total_read': total_read,
            'hf_books': hf_books,
            'hf_ratio': round(hf_ratio, 4),
            'cohort': cohort,
            'all_shelves': json.dumps(shelf_data),
        }

        return persona

    # ─── Main pipeline ───

    def run(self, genre="historical-fiction", max_books=10, max_reviewer_pages=2,
            min_reviews=50, min_books_read=100):
        """Full pipeline: genre -> books -> reviewers -> classify."""
        self.start()

        try:
            # Phase 0: Get books
            books = self.get_books_from_genre(genre, max_books=max_books)
            if not books:
                print("No books found. Exiting.")
                return

            # Phase 1: Extract reviewers
            print(f"\n=== Phase 1: Extracting Users from {len(books)} Books ===")
            new_reviewers = set()
            for i, book_url in enumerate(books):
                print(f"\n[Book {i+1}/{len(books)}]")
                reviewers = self.extract_reviewers_from_book(book_url, max_pages=max_reviewer_pages)
                new_reviewers.update(reviewers)

            # Filter to only new reviewers
            to_process = new_reviewers - self.seen_reviewers
            print(f"\n=== Phase 1 Complete. {len(new_reviewers)} reviewers found, {len(to_process)} new to process. ===")

            # Phase 2: Profile and classify
            print(f"\n=== Phase 2: Profiling and Classifying ===")
            classified = 0
            skipped = 0

            for i, url in enumerate(to_process):
                print(f"\n[{i+1}/{len(to_process)}] ", end="")
                persona = self.profile_and_classify_user(url, min_reviews=min_reviews, min_books_read=min_books_read)

                if persona:
                    self.personas.append(persona)
                    self._save_persona(persona)
                    classified += 1
                    print(f"-> {persona['cohort']} (reviews={persona['review_count']}, read={persona['total_read']}, hf={persona['hf_books']})")
                else:
                    skipped += 1
                    print(f"-> skipped (below thresholds)")

                self.seen_reviewers.add(url)
                self._save_progress()

                # Periodic summary
                if (i + 1) % 10 == 0:
                    print(f"\n  [progress] Processed {i+1}/{len(to_process)}: {classified} classified, {skipped} skipped")

            print(f"\n=== Done! ===")
            print(f"  Total classified: {classified}")
            print(f"  Total skipped: {skipped}")
            print(f"  Results saved to: {OUTPUT_CSV}")

        finally:
            self.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--genre', default='historical-fiction', help='Genre tag to scrape')
    parser.add_argument('--max-books', type=int, default=10, help='Max books to process')
    parser.add_argument('--max-pages', type=int, default=2, help='Max review pages per book')
    parser.add_argument('--min-reviews', type=int, default=50, help='Min reviews for user to qualify')
    parser.add_argument('--min-read', type=int, default=100, help='Min books read for user to qualify')
    parser.add_argument('--visible', action='store_true', help='Show browser window')
    args = parser.parse_args()

    scraper = GoodreadsScraper(headless=not args.visible)
    scraper.run(
        genre=args.genre,
        max_books=args.max_books,
        max_reviewer_pages=args.max_pages,
        min_reviews=args.min_reviews,
        min_books_read=args.min_read,
    )
