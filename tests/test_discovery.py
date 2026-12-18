"""How agents and search engines find Témoin: llms.txt, the cards, A2A, robots, sitemap, and the page's own tags."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from test_roundtrip import started

A2A = {"content-type": "application/json", "a2a-version": "1.0"}


def send(text: str | None = None, data: dict[str, Any] | None = None) -> dict[str, Any]:
    part: dict[str, Any] = {"text": text} if text is not None else {"data": data}
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "SendMessage",
        "params": {"message": {"messageId": "m1", "role": "ROLE_USER", "parts": [part]}},
    }


async def test_discovery_documents_name_every_tool(tmp_path: Path) -> None:
    async with started(tmp_path) as (c, _, _):
        llms = await c.get("/llms.txt")
        assert llms.status_code == 200 and "/a2a" in llms.text
        assert all(f"- {name}: " in llms.text for name in ("create_task", "get_verdict", "get_track_record"))
        card = (await c.get("/mcp/server-card")).json()
        assert card["remotes"][0]["url"].endswith("/mcp")
        assert card["_meta"]["app.temoin/tools"] == ["create_task", "get_verdict", "get_track_record"]
        agent = (await c.get("/.well-known/agent-card.json")).json()
        tags = {s["id"]: s["tags"][1] for s in agent["skills"]}
        assert tags == {"create_task": "creates-a-task", "get_verdict": "read-only", "get_track_record": "read-only"}
        assert all(s["examples"] for s in agent["skills"])
        assert agent["supportedInterfaces"][0]["url"].endswith("/a2a")
        catalog = (await c.get("/.well-known/ai-catalog.json")).json()
        assert len(catalog["entries"]) == 2
        again = await c.get("/llms.txt", headers={"if-none-match": llms.headers["etag"]})
        assert again.status_code == 304
        robots = await c.get("/robots.txt")
        assert "Sitemap:" in robots.text and "Disallow: /c/" in robots.text
        assert "<loc>" in (await c.get("/sitemap.xml")).text


async def test_a2a_opens_a_task_from_text_and_reads_it_back_by_id(tmp_path: Path) -> None:
    async with started(tmp_path) as (c, _, _):
        opened = (await c.post("/a2a", headers=A2A, json=send("Drop the parcel in the bin"))).json()
        body = opened["result"]["message"]["parts"][1]["data"]
        assert body["skill"] == "create_task" and body["ok"] and body["code"]
        from temoin.discovery import ask_of

        for tail in ("-?", "_.", "x"):  # an id that ends in - or _ is read whole
            assert ask_of({"messageId": "m", "role": "ROLE_USER", "parts": [{"text": f"see t_abcdefgh{tail}"}]})[1][
                "task_id"
            ].startswith("t_abcdefgh")
        read = (await c.post("/a2a", headers=A2A, json=send(f"what about {body['task_id']}?"))).json()
        assert read["result"]["message"]["parts"][1]["data"]["status"] == "awaiting_clip"
        by_data = (await c.post("/a2a", headers=A2A, json=send(data={"skill": "get_verdict", "task_id": body["task_id"]}))).json()
        assert by_data["result"]["message"]["parts"][1]["data"]["task_id"] == body["task_id"]
        old = (await c.post("/a2a", headers={"content-type": "application/json"}, json=send("x y z"))).json()
        assert old["error"]["code"] == -32009
        assert (await c.post("/a2a", headers=A2A, content=b"{")).json()["error"]["code"] == -32700


async def test_the_home_page_carries_search_tags_and_structured_data(tmp_path: Path) -> None:
    async with started(tmp_path) as (c, _, _):
        home = await c.get("/")
        assert home.status_code == 200
        html = home.text
        assert '<link rel="canonical"' in html and "twitter:card" in html and "og:image" in html
        ld = html.split('<script type="application/ld+json">', 1)[1].split("</script>", 1)[0]
        assert json.loads(ld)["@type"] == "SoftwareApplication"
        assert isinstance(httpx.Headers(home.headers).get("content-security-policy"), str)
        # The Product Hunt badge comes from web/facts.json, and the policy lets its one image host through
        assert 'class="ph-badge"' in html and "post_id=1368744" in html
        assert "img-src 'self' data: https://api.producthunt.com;" in home.headers["content-security-policy"]


async def test_a_browser_opening_mcp_lands_on_the_connect_steps(tmp_path: Path) -> None:
    async with started(tmp_path) as (c, _, _):
        page = await c.get("/mcp", headers={"accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
        assert page.status_code == 303 and page.headers["location"] == "/#connect"
        # Anything that is not a browser asking for a page goes on to the MCP transport, which refuses a GET without
        # text/event-stream (406). A GET that does ask for the stream is never redirected (checked by the accept rule).
        plain = await c.get("/mcp", headers={"accept": "application/json"})
        assert plain.status_code == 406
