import os
from html import escape
from urllib.parse import urlsplit

import chz
from aiohttp import ClientError, ClientSession, ClientTimeout
from gpt_oss.tools.simple_browser.backend import Backend, BackendError, VIEW_SOURCE_PREFIX
from gpt_oss.tools.simple_browser.page_contents import PageContents, process_html
from markdown_it import MarkdownIt


_MARKDOWN = MarkdownIt("commonmark", {"html": False})


def is_web_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return (
            parsed.scheme in ("http", "https")
            and bool(parsed.hostname)
            and parsed.username is None
            and not any(character.isspace() for character in url)
        )
    except ValueError:
        return False


@chz.chz(typecheck=True)
class ParallelBackend(Backend):
    base_url: str = "https://api.parallel.ai"

    async def _request(self, session: ClientSession, path: str, payload: dict) -> list:
        api_key = os.environ.get("PARALLEL_API_KEY")
        if not api_key:
            raise BackendError("Set PARALLEL_API_KEY to use the Parallel browser.")

        try:
            async with session.post(
                f"{self.base_url}{path}",
                json=payload,
                headers={"x-api-key": api_key},
                timeout=ClientTimeout(total=30),
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    raise BackendError(f"Parallel {path} returned HTTP {response.status}.")
                data = await response.json()
        except (ClientError, TimeoutError, ValueError):
            raise BackendError(f"Parallel {path} request failed.") from None

        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise BackendError(f"Parallel {path} returned an invalid results payload.")
        return data["results"]

    async def search(self, query: str, topn: int, session: ClientSession) -> PageContents:
        results = await self._request(
            session,
            "/v1/search",
            {
                "search_queries": [query],
                "mode": "fast",
                "advanced_settings": {"max_results": topn},
            },
        )

        rows = []
        for result in results:
            url = result["url"]
            if not is_web_url(url):
                continue
            title = result.get("title") or url
            excerpt = " ".join(result.get("excerpts") or [])
            rows.append(f'<li><a href="{escape(url)}">{escape(title)}</a> {escape(excerpt)}</li>')

        body = "<ol>" + "".join(rows) + "</ol>" if rows else "<p>No results found.</p>"
        return process_html(f"<div><h1>Search results</h1>{body}</div>", "", query)

    async def fetch(self, url: str, session: ClientSession) -> PageContents:
        url = url.removeprefix(VIEW_SOURCE_PREFIX)
        if not is_web_url(url):
            raise BackendError("Open expects an absolute HTTP or HTTPS URL.")

        results = await self._request(
            session,
            "/v1/extract",
            {
                "urls": [url],
                "advanced_settings": {"full_content": {"max_chars_per_result": 24000}},
            },
        )
        if not results:
            raise BackendError("Parallel returned no content for this URL.")

        result = results[0]
        content = result.get("full_content") or "\n\n".join(result.get("excerpts") or [])
        if not content.strip():
            raise BackendError("Parallel returned no content for this URL.")

        return process_html(
            html=f"<div>{_MARKDOWN.render(content)}</div>",
            url=url,
            title=result.get("title"),
            display_urls=True,
        )
