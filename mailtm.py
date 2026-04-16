"""
mail.tm API wrapper — free disposable email for Goodreads registration.
No API key required. 8 QPS rate limit per IP.
"""
import requests
import random
import string
import time

BASE = "https://api.mail.tm"


def _random_username(length=10):
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=length))


def get_domains():
    """Return list of available domain strings."""
    r = requests.get(f"{BASE}/domains", timeout=10)
    r.raise_for_status()
    data = r.json()
    # API returns {"hydra:member": [{"id": ..., "domain": "..."}, ...]}
    return [d["domain"] for d in data.get("hydra:member", [])]


def create_account(username=None, password=None, domain=None):
    """
    Create a new mail.tm account.
    Returns dict with: address, password, account_id
    """
    if domain is None:
        domains = get_domains()
        domain = random.choice(domains)
    if username is None:
        username = _random_username()
    if password is None:
        password = "".join(random.choices(string.ascii_letters + string.digits, k=14))

    address = f"{username}@{domain}"

    r = requests.post(
        f"{BASE}/accounts",
        json={"address": address, "password": password},
        timeout=10,
    )
    r.raise_for_status()
    account_data = r.json()

    return {
        "address": address,
        "password": password,
        "account_id": account_data.get("id"),
    }


def get_token(address, password):
    """
    Authenticate and get a JWT bearer token.
    Returns the token string.
    """
    r = requests.post(
        f"{BASE}/token",
        json={"address": address, "password": password},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()["token"]


def get_messages(token, page=1):
    """
    Fetch inbox messages for the authenticated account.
    Returns list of message summaries (id, from, subject, date, etc.).
    """
    r = requests.get(
        f"{BASE}/messages",
        headers={"Authorization": f"Bearer {token}"},
        params={"page": page},
        timeout=10,
    )
    r.raise_for_status()
    data = r.json()
    return data.get("hydra:member", [])


def get_message(token, message_id):
    """
    Fetch full message content by ID.
    Returns dict with html, text, subject, from, etc.
    """
    r = requests.get(
        f"{BASE}/messages/{message_id}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()


def wait_for_email(token, timeout=120, poll_interval=5, keyword=None):
    """
    Poll inbox until a matching email arrives (or timeout).
    If keyword is provided, filters messages whose subject or from contains it.
    Returns the full message dict, or None if timed out.
    """
    start = time.time()
    while time.time() - start < timeout:
        messages = get_messages(token)
        for msg in messages:
            if keyword is None:
                return get_message(token, msg["id"])
            subj = msg.get("subject", "").lower()
            frm = msg.get("from", {}).get("address", "").lower()
            if keyword.lower() in subj or keyword.lower() in frm:
                return get_message(token, msg["id"])
        print(f"  [mail.tm] No matching email yet, polling again in {poll_interval}s...")
        time.sleep(poll_interval)
    print(f"  [mail.tm] Timed out after {timeout}s waiting for email.")
    return None
