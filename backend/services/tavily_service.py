import httpx

from .config import TAVILY_API_KEY


def tavily_search(query: str, max_results: int = 5) -> list[dict]:
    res = httpx.post(
        "https://api.tavily.com/search",
        headers={"Authorization": f"Bearer {TAVILY_API_KEY}"},
        json={
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",
            "include_answer": False,
        },
        timeout=25,
    )
    res.raise_for_status()
    return [
        {"title": r.get("title", ""), "url": r.get("url", ""), "content": (r.get("content") or "")[:1200]}
        for r in res.json().get("results", [])
    ]
