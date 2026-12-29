"""使用说明: the website with the user guide, and the same pages on GitHub when it cannot be reached."""

from __future__ import annotations

import threading
import urllib.error
import urllib.request
import webbrowser

GUIDE = "https://mguo.dpdns.org/tidyppt-station/"
BACKUP = "https://tony2015116.github.io/tidyppt-station/"


def answers(url: str, timeout: int = 5) -> bool:
    """Whether the page is there. A site that only refuses programs (403) still opens in a browser."""
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "tidyppt-station"})
        with urllib.request.urlopen(request, timeout=timeout):
            return True
    except urllib.error.HTTPError as error:
        return error.code < 500 and error.code not in (404, 410)
    except (OSError, ValueError):
        return False


def best() -> str:
    """The guide; the backup only when the guide does not answer and the backup does."""
    return BACKUP if not answers(GUIDE) and answers(BACKUP) else GUIDE


def open_guide() -> threading.Thread:
    """In the background, so that the window does not wait for the network."""
    thread = threading.Thread(target=lambda: webbrowser.open(best()), daemon=True)
    thread.start()
    return thread


def open_backup() -> None:
    webbrowser.open(BACKUP)
