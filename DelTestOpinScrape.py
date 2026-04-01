import os
import re
import shutil
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
from urllib.parse import urljoin

# -----------------------------
# CONFIG
# -----------------------------
BASE_URL = "https://courts.delaware.gov"
OPINIONS_URL = "https://courts.delaware.gov/opinions/"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
OUT_DIR = "Recent_Opinions"

# -----------------------------
# SCRAPER
# -----------------------------
def get_recent_opinion_links(days_back: int = 1) -> tuple[list[str], list[str]]:
    target_dates = {
        (datetime.now() - timedelta(days=delta)).strftime("%m/%d/%Y")
        for delta in range(days_back + 1)
    }

    r = requests.get(OPINIONS_URL, headers=HEADERS, timeout=20)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    links: set[str] = set()
    for row in soup.find_all("tr"):
        text = row.get_text(" ", strip=True)
        if any(d in text for d in target_dates):
            for a in row.find_all("a", href=True):
                href = a["href"]
                if "Download.aspx?id=" in href:
                    links.add(urljoin(BASE_URL, href))

    return sorted(links), sorted(target_dates)

# -----------------------------
# DOWNLOAD / FILESYSTEM
# -----------------------------
def safe_filename(name: str) -> str:
    name = name.strip().replace("\n", " ")
    name = re.sub(r"[<>:\"/\\|?*\x00-\x1F]", "_", name)
    name = re.sub(r"\s+", " ", name)
    return name[:180] if len(name) > 180 else name

def filename_from_response(resp: requests.Response, fallback: str) -> str:
    cd = resp.headers.get("Content-Disposition", "")
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', cd, flags=re.IGNORECASE)
    return safe_filename(m.group(1)) if m else safe_filename(fallback)

def empty_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    for entry in os.listdir(path):
        full = os.path.join(path, entry)
        # Remove files, symlinks, and folders
        if os.path.isdir(full) and not os.path.islink(full):
            shutil.rmtree(full)
        else:
            os.remove(full)

def download_file(session: requests.Session, url: str, out_dir: str) -> str:
    with session.get(url, headers=HEADERS, timeout=60, stream=True) as resp:
        resp.raise_for_status()

        # Fallback file name based on ID parameter
        m = re.search(r"[?&]id=(\d+)", url, flags=re.IGNORECASE)
        fallback = f"opinion_{m.group(1) if m else 'download'}.pdf"

        filename = filename_from_response(resp, fallback)
        path = os.path.join(out_dir, filename)

        # Overwrite by replacement
        with open(path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)

    return path

# -----------------------------
# RUN
# -----------------------------
if __name__ == "__main__":
    # Ensure repo folder always contains ONLY the latest scrape's files
    empty_dir(OUT_DIR)

    links, dates = get_recent_opinion_links(days_back=1)
    print(f"Found {len(links)} opinions for {', '.join(dates)}")

    with requests.Session() as session:
        for url in links:
            try:
                saved_path = download_file(session, url, OUT_DIR)
                print(f"Downloaded: {url}\n  -> {saved_path}")
            except requests.RequestException as e:
                print(f"FAILED: {url}\n  -> {e}")

import subprocess
from datetime import datetime

def git_commit_and_push():
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    message = f"Update Delaware opinions scrape ({timestamp})"

    # Stage everything (including deletions from directory wipe)
    subprocess.run(
        ["git", "add", "-A"],
        check=True
    )

    # Commit (will fail if no changes; we handle that)
    commit = subprocess.run(
        ["git", "commit", "-m", message],
        capture_output=True,
        text=True
    )

    if commit.returncode != 0:
        if "nothing to commit" in commit.stdout.lower():
            return
        else:
            raise RuntimeError(commit.stderr)

    # Push to origin/main
    subprocess.run(
        ["git", "push", "origin", "main"],
        check=True
    )

# ---- call this LAST ----
git_commit_and_push()