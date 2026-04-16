"""
Goodreads account registration via Playwright + mail.tm.
Creates disposable email, registers on Goodreads, verifies email, saves cookies.
"""
import sys
import os
import json
import time
import random
import string
import re
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mailtm
from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth

COOKIE_FILE = Path(__file__).parent / "goodreads_cookies.json"
ACCOUNT_FILE = Path(__file__).parent / "goodreads_account.json"

GOODREADS_REGISTER_URL = (
    "https://www.goodreads.com/ap/register"
    "?language=en_US"
    "&openid.assoc_handle=amzn_goodreads_web_na"
    "&openid.claimed_id=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0%2Fidentifier_select"
    "&openid.identity=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0%2Fidentifier_select"
    "&openid.mode=checkid_setup"
    "&openid.ns=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0"
    "&openid.return_to=https%3A%2F%2Fwww.goodreads.com%2Fap-handler%2Fregister"
    "&siteState=eyJyZXR1cm5fdXJsIjoiaHR0cHM6Ly93d3cuZ29vZHJlYWRzLmNvbS8ifQ%3D%3D"
)

GOODREADS_SIGNIN_URL = (
    "https://www.goodreads.com/ap/signin"
    "?openid.assoc_handle=amzn_goodreads_web_na"
    "&openid.claimed_id=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0%2Fidentifier_select"
    "&openid.identity=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0%2Fidentifier_select"
    "&openid.mode=checkid_setup"
    "&openid.ns=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0"
    "&openid.pape.max_auth_age=0"
    "&openid.return_to=https%3A%2F%2Fwww.goodreads.com%2Fap-handler%2Fsign-in"
    "&relyingParty=GOODREADS"
)


def _random_name():
    first = random.choice([
        "Alex", "Jordan", "Morgan", "Casey", "Riley", "Quinn", "Avery",
        "Cameron", "Dakota", "Emery", "Finley", "Harper", "Jamie", "Kendall",
        "Logan", "Madison", "Nico", "Parker", "Reese", "Sage", "Taylor", "Blake"
    ])
    last = random.choice([
        "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller",
        "Davis", "Rodriguez", "Martinez", "Anderson", "Taylor", "Thomas", "Moore"
    ])
    return f"{first} {last}"


def _random_password(length=16):
    chars = string.ascii_letters + string.digits + "!@#$"
    pwd = "".join(random.choices(chars, k=length))
    if not any(c.isupper() for c in pwd):
        pwd = pwd[:4] + random.choice(string.ascii_uppercase) + pwd[5:]
    if not any(c.islower() for c in pwd):
        pwd = pwd[:4] + random.choice(string.ascii_lowercase) + pwd[5:]
    if not any(c.isdigit() for c in pwd):
        pwd = pwd[:4] + random.choice(string.digits) + pwd[5:]
    return pwd


class GRSession:
    """Manages a single Playwright browser session for Goodreads interactions."""

    def __init__(self, headless=True):
        self.headless = headless
        self.pw = None
        self.browser = None
        self.context = None
        self.page = None

    def start(self):
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(
            headless=self.headless,
            args=[
                '--no-sandbox',
                '--disable-blink-features=AutomationControlled',
                '--disable-dev-shm-usage',
            ]
        )
        self.context = self.browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            viewport={"width": 1920, "height": 1080},
            locale="en-US",
            timezone_id="America/New_York",
        )
        self.page = self.context.new_page()
        Stealth().apply_stealth_sync(self.page)

    def close(self):
        if self.browser:
            self.browser.close()
        if self.pw:
            self.pw.stop()

    def save_cookies(self):
        cookies = self.context.cookies()
        with open(COOKIE_FILE, 'w') as f:
            json.dump(cookies, f, indent=2)
        print(f"  [GR] Saved {len(cookies)} cookies to {COOKIE_FILE}")

    def register(self, email, password, name=None):
        """Submit the Goodreads registration form."""
        if name is None:
            name = _random_name()

        print(f"  [GR] Navigating to registration page...")
        self.page.goto(GOODREADS_REGISTER_URL, wait_until="domcontentloaded", timeout=30000)
        time.sleep(random.uniform(2, 4))

        print(f"  [GR] Filling registration form for {name}...")
        self.page.fill('#ap_customer_name', name)
        time.sleep(random.uniform(0.5, 1.5))
        self.page.fill('#ap_email', email)
        time.sleep(random.uniform(0.5, 1.5))
        self.page.fill('#ap_password', password)
        time.sleep(random.uniform(0.5, 1.5))
        self.page.fill('#ap_password_check', password)
        time.sleep(random.uniform(0.5, 1.5))

        print(f"  [GR] Submitting form...")
        self.page.click('#continue')

        try:
            self.page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        time.sleep(random.uniform(3, 6))

        print(f"  [GR] Current URL: {self.page.url}")
        print(f"  [GR] Page title: {self.page.title()}")

        # Screenshot for debugging
        self.page.screenshot(path=str(Path(__file__).parent / "register_result.png"))

    def login(self, email, password):
        """Log in via the Amazon auth portal."""
        print(f"  [GR] Navigating to sign-in page...")
        self.page.goto(GOODREADS_SIGNIN_URL, wait_until="domcontentloaded", timeout=30000)
        time.sleep(random.uniform(2, 4))

        self.page.fill('#ap_email', email)
        time.sleep(random.uniform(0.5, 1.5))
        self.page.fill('#ap_password', password)
        time.sleep(random.uniform(0.5, 1.5))

        self.page.click('#signInSubmit')

        try:
            self.page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        time.sleep(random.uniform(3, 6))

        print(f"  [GR] After login - URL: {self.page.url}")
        print(f"  [GR] Page title: {self.page.title()}")

        self.page.screenshot(path=str(Path(__file__).parent / "login_result.png"))


def extract_verification_link(message_content):
    """Extract the Goodreads verification URL from email content."""
    patterns = [
        r'https?://www\.goodreads\.com/ap/[a-zA-Z0-9_/:-]+\?[^"<>\s]+',
        r'https?://www\.goodreads\.com/[a-zA-Z0-9_/:-]*verify[a-zA-Z0-9_/:-]*\?[^"<>\s]+',
        r'https?://www\.goodreads\.com/[a-zA-Z0-9_/:-]*confirm[a-zA-Z0-9_/:-]*\?[^"<>\s]+',
    ]
    for pattern in patterns:
        matches = re.findall(pattern, message_content)
        for match in matches:
            match = match.replace('&amp;', '&').replace('\"', '"')
            if 'verify' in match.lower() or 'confirm' in match.lower() or '/ap/' in match:
                return match
    # Fallback
    all_gr_urls = re.findall(r'https?://www\.goodreads\.com/[^\s"<>\']+', message_content)
    for url in all_gr_urls:
        url = url.replace('&amp;', '&')
        if '/ap/' in url or 'verify' in url.lower() or 'confirm' in url.lower():
            return url
    return None


def create_and_verify_account(headless=True):
    """Full flow: create mail.tm account -> register Goodreads -> verify -> save cookies."""
    print("=== Step 1: Creating disposable email ===")
    acct = mailtm.create_account()
    email = acct['address']
    password = acct['password']
    print(f"  Email: {email}")

    session = GRSession(headless=headless)
    session.start()

    try:
        print("\n=== Step 2: Registering Goodreads account ===")
        session.register(email, password)

        print("\n=== Step 3: Verifying email ===")
        print(f"  [mail.tm] Authenticating for {email}...")
        token = mailtm.get_token(email, password)

        print(f"  [mail.tm] Waiting for Goodreads verification email (up to 180s)...")
        message = mailtm.wait_for_email(token, timeout=180, poll_interval=8, keyword="goodreads")

        if not message:
            print(f"  [!] No verification email with 'goodreads' keyword. Trying without filter...")
            messages = mailtm.get_messages(token)
            if messages:
                print(f"  [mail.tm] Found {len(messages)} message(s):")
                for m in messages:
                    print(f"    From: {m.get('from')}, Subject: {m.get('subject')}")
                message = mailtm.get_message(token, messages[0]['id'])

        if not message:
            print(f"  [!] No messages received. Registration may have failed.")
            # Save account info anyway for manual retry
            with open(ACCOUNT_FILE, 'w') as f:
                json.dump({"email": email, "password": password, "status": "unverified"}, f, indent=2)
            return False

        print(f"  [mail.tm] Got email: {message.get('subject', 'No subject')}")

        # Search in both html and text
        html_content = message.get('html', '') or ''
        text_content = message.get('text', '') or ''
        verify_url = extract_verification_link(html_content) or extract_verification_link(text_content)

        if not verify_url:
            print(f"  [!] Could not find verification link in email")
            print(f"  Email text preview: {text_content[:500]}")
            # Save for manual inspection
            with open(Path(__file__).parent / "last_email.txt", 'w') as f:
                f.write(text_content)
                f.write("\n\n--- HTML ---\n\n")
                f.write(html_content)
            return False

        print(f"  [GR] Found verification link: {verify_url[:80]}...")

        session.page.goto(verify_url, wait_until="networkidle", timeout=30000)
        time.sleep(random.uniform(3, 6))

        print(f"  [GR] After verification - URL: {session.page.url}")
        print(f"  [GR] Page title: {session.page.title()}")

        session.page.screenshot(path=str(Path(__file__).parent / "verify_result.png"))

        session.save_cookies()

        with open(ACCOUNT_FILE, 'w') as f:
            json.dump({
                "email": email,
                "password": password,
                "profile_url": session.page.url,
                "status": "verified"
            }, f, indent=2)

        print("\n=== Account created and verified successfully! ===")
        return True

    finally:
        session.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--visible', action='store_true', help='Show browser window')
    args = parser.parse_args()

    create_and_verify_account(headless=not args.visible)
