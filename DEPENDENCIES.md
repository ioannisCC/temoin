# Dependencies and credits

## Runtime packages

| Package | Version | Licence | What it does here |
|---|---|---|---|
| mcp | 2.3.0 | MIT | The MCP server agents call (low-level Server, Streamable HTTP) |
| openai | 3.72.0 | Apache-2.0 | GPT-6.3 Astra through the Responses API `video_read` tool |
| starlette | 1.x | BSD-3 | Pages, upload, clip serving with range requests |
| uvicorn | 0.58+ | BSD-3 | ASGI server |
| pydantic | 2.14 | MIT | Tool arguments and Astra's report, parsed at the edge |
| httpx | 0.29 | BSD-3 | Test client |
| python-multipart | 0.0.20+ | Apache-2.0 | The no-script upload form |
| ffmpeg | Debian package | LGPL/GPL | Normalises clips; cuts frames and sound for each read |

Development only: ruff, mypy, pytest, pytest-asyncio, uv.

## Fonts (SIL Open Font License 1.1, licence files beside each font in `web/assets/fonts/`)

- Fraunces, by Undercase Type
- Instrument Sans, by Instrument
- JetBrains Mono, by JetBrains

## Brand and landing (2026-12-17)

- **Fraunces, Instrument Sans, JetBrains Mono** (SIL Open Font License 1.1; licences in `web/assets/fonts/OFL-*.txt`), self-hosted from Google Fonts. Chosen by the owner's brand kit "Le o".
- **Le o brand kit**: the owner's; marks in `web/assets/brand/` are drawn from its geometry. `scripts/build_wordmark.py` outlines the wordmark (fontTools, uharfbuzz).
- **Layout reference**: the H1DR4 partner page (h1dr4.dev/partners), found with the Taste Engine; pacing only, no code, colours or type taken.
- **unslop** by Damir Sokolovsky (github.com/heydamir/unslop, CC BY 4.0): its audit list and copy pass guided the landing copy. No code used.

## The launch film (`launch/temoin-launch.mp4`)

- **Footage**: one Mixkit stock clip, "Man in his living room finishes packing a box" (Mixkit Stock Video Free
  License, which allows YouTube and commercial use), with the spoken code and the action sound added.
- **Music**: generated with ElevenLabs Music on the owner's account. **Voice**: OpenAI text-to-speech.
- **Everything else** is drawn in HTML from the site's own CSS and the product's real verdict card, recorded frame by
  frame.

