"""Turn a Parallel Task result into a standalone Markdown report."""

from __future__ import annotations

import json
from typing import Any


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def collect_sources(basis: Any) -> list[tuple[str, str]]:
    """Return unique (title, url) pairs from a result's basis, in first-seen order."""
    seen: set[str] = set()
    sources: list[tuple[str, str]] = []
    for field_basis in basis or []:
        for citation in _get(field_basis, "citations") or []:
            url = _get(citation, "url")
            if not url or url in seen:
                continue
            seen.add(url)
            title = (_get(citation, "title") or url).replace("[", "\\[").replace("]", "\\]")
            sources.append((title, url))
    return sources


def render_markdown(*, topic: str, research_id: str, processor: str, result: Any) -> str:
    output = _get(result, "output")
    run = _get(result, "run")
    content = _get(output, "content")

    if isinstance(content, str):
        body = content.strip()
    else:
        # An "auto" or JSON output schema returns structured content instead of Markdown.
        body = "```json\n" + json.dumps(content, indent=2, ensure_ascii=False) + "\n```"

    lines = [
        f"# {topic}",
        "",
        f"_Research ID `{research_id}` · Parallel run `{_get(run, 'run_id', '?')}` · "
        f"processor `{processor}`_",
        "",
        body,
        "",
    ]
    sources = collect_sources(_get(output, "basis"))
    if sources:
        lines += ["## Sources", ""]
        lines += [f"{i}. [{title}]({url})" for i, (title, url) in enumerate(sources, start=1)]
        lines.append("")
    return "\n".join(lines)
