"""SSRF-safe HTTP fetcher using httpx + BeautifulSoup with optional Playwright fallback."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urljoin

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from roboscout.security.sanitizer import sanitize_html_to_text
from roboscout.security.url_guard import UnsafeURLError, validate_public_url

logger = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (compatible; RoboScoutAI/0.1; +https://github.com/local/roboscout-ai)"
)
_JS_SHELL_INDICATORS = (
    "enable javascript",
    "you need to enable javascript",
    "__next_data__",
    "loading...",
    "id=\"root\"></div>",
    "id=\"app\"></div>",
)


@dataclass
class FetchResult:
    url: str
    final_url: str
    status_code: int
    raw_html: str
    plain_text: str
    fetch_method: str  # http | playwright
    error: Optional[str] = None


def _looks_js_rendered(raw_html: str, plain_text: str) -> bool:
    if len(plain_text.strip()) >= 250:
        return False
    lower = raw_html.lower()
    return any(ind in lower for ind in _JS_SHELL_INDICATORS) or len(plain_text.strip()) < 100


def _fetch_with_playwright(url: str, timeout_ms: int = 25000) -> FetchResult:
    """Render a JS-heavy careers page with headless Chromium if Playwright is installed."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(user_agent=_USER_AGENT)
            response = page.goto(url, wait_until="networkidle", timeout=timeout_ms)
            final_url = page.url
            validate_public_url(final_url, resolve_dns=True)
            html = page.content()
            status_code = response.status if response else 200
            text = sanitize_html_to_text(html)
            return FetchResult(
                url=url,
                final_url=final_url,
                status_code=status_code,
                raw_html=html,
                plain_text=text,
                fetch_method="playwright",
            )
        finally:
            browser.close()


def _safe_http_get(
    url: str,
    *,
    client: httpx.Client,
    timeout: float,
    max_redirects: int = 5,
    resolve_dns: bool = True,
) -> httpx.Response:
    """Follow redirects manually while SSRF-validating every single hop."""
    current = url
    for _ in range(max_redirects + 1):
        validate_public_url(current, resolve_dns=resolve_dns)
        resp = client.get(current, timeout=timeout, follow_redirects=False)
        if resp.is_redirect and "location" in resp.headers:
            next_url = urljoin(current, resp.headers["location"])
            current = next_url
            continue
        return resp
    raise UnsafeURLError(f"Too many redirects while fetching {url}")


def fetch_page(
    url: str,
    *,
    timeout: float = 20.0,
    max_retries: int = 3,
    enable_playwright_fallback: bool = True,
    playwright_timeout_ms: int = 25000,
    client: Optional[httpx.Client] = None,
    resolve_dns: bool = True,
) -> FetchResult:
    """Fetch a public job page safely, falling back to Playwright only for JS shells."""
    try:
        validate_public_url(url, resolve_dns=resolve_dns)
    except UnsafeURLError as exc:
        return FetchResult(
            url=url,
            final_url=url,
            status_code=0,
            raw_html="",
            plain_text="",
            fetch_method="http",
            error=f"Unsafe URL blocked: {exc}",
        )

    @retry(
        stop=stop_after_attempt(max(1, max_retries)),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        reraise=True,
    )
    def _do_fetch(c: httpx.Client) -> httpx.Response:
        return _safe_http_get(url, client=c, timeout=timeout, resolve_dns=resolve_dns)

    try:
        if client is not None:
            resp = _do_fetch(client)
        else:
            with httpx.Client(headers={"User-Agent": _USER_AGENT}) as local:
                resp = _do_fetch(local)

        raw_html = resp.text or ""
        plain_text = sanitize_html_to_text(raw_html)
        result = FetchResult(
            url=url,
            final_url=str(resp.url),
            status_code=resp.status_code,
            raw_html=raw_html,
            plain_text=plain_text,
            fetch_method="http",
        )
    except UnsafeURLError as exc:
        return FetchResult(
            url=url,
            final_url=url,
            status_code=0,
            raw_html="",
            plain_text="",
            fetch_method="http",
            error=f"Unsafe redirect blocked: {exc}",
        )
    except Exception as exc:
        return FetchResult(
            url=url,
            final_url=url,
            status_code=0,
            raw_html="",
            plain_text="",
            fetch_method="http",
            error=str(exc),
        )

    if (
        enable_playwright_fallback
        and result.status_code == 200
        and _looks_js_rendered(result.raw_html, result.plain_text)
    ):
        try:
            pw_result = _fetch_with_playwright(result.final_url, timeout_ms=playwright_timeout_ms)
            if len(pw_result.plain_text) > len(result.plain_text):
                return pw_result
        except Exception as exc:
            logger.info("Playwright fallback skipped/failed for %s: %s", url, exc)

    return result
