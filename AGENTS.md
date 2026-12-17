# Témoin (code name `temoin`)

Témoin checks, from a short phone clip, that a real-world task actually happened before an agent pays for it. An
agent calls `create_task`, the worker films the task saying a one-time code, GPT-6.3 Astra reads motion and sound on
one timeline, and the agent gets `confirmed` or `unverified`, the evidence second and a reason. GPT-6.3 Astra
Challenge (Product Hunt): build Thu 17 Dec 15:45 → launch scheduled by Fri 18 Dec 09:59 (Europe/Athens).

**Live state is in `PROJECT_LOG.md`** (local, gitignored): read its "Current state" first; update it after each stretch.

## Where things are

| Path | What |
|---|---|
| `src/temoin/` | `mcp_server.py` (the two tools and `answer_tool`, the one call path), `discovery.py` (llms.txt, cards, A2A, robots), `service.py` (tasks, uploads, checks), `astra.py` (the only OpenAI port), `verdict.py` (the rules), `web.py` and `landing.py` (pages), `brand.py` (the seal-o). |
| `web/` | `assets/` (CSS, JS, fonts, brand marks) and `facts.json`: launch facts the home page shows; null means not measured. |
| `docs/decisions/` | One dated file per one-way door. |
| `docs/demo.md` | The demo: one sentence, the cast, the 60-second film, what is mocked. |
| `eval/` | The test protocol (`SHOOT.md`), the manifest, the seal and the eval runner. Footage stays local (`footage/`, `sealed/`). |
| `docs/refs/`, the brief, `PROJECT_LOG.md`, `scratch/` | Local only, never in git. Check a claim against its source before it carries a decision. |

Brand: the owner's Le o kit on the board-14 paper. Paper `#DDD4C5`, one blue `#0A43B0` for every word, panels `#E8E1D4`; Fraunces speaks,
Instrument Sans works, JetBrains Mono only for machine values. No grey text, no tints, no second colour. Copy is short
and plain: no eyebrow labels, no walls of text.

## Rules

1. **Astra observes; code decides.** `verdict.decide()` is the only place a verdict is made. Astra never sees the code.
2. **When unsure, `unverified`.** Any failure, gap or low confidence lands there; a false confirm is the one error that matters.
3. Parse outside input once, at the edge: tool args (`contracts.py`), Astra's report (`verdict.Observation`), uploads (`media.py`).
4. A refusal is a returned value from a closed list (`contracts.ReasonCode`, `service.UploadRefusal`). Add, never rename.
5. Secrets: `config.py` is the only reader. Agents never read `.env*`, never print, list or hash a secret.
6. Every answer says its mode (`live` or `fixture`). A fixture is never shown as live.
7. Log through `emit(event, attrs)`; never clip content.
8. Stage wording: name only the clients tested; anything not built is "designed"; never name competitors in public.
9. Credit what we did not build in `DEPENDENCIES.md`.
10. Stage explicit paths only; never force-push. Deploy with `make ship` and confirm the live commit.

## Commands

`make check` (ruff, format, mypy strict, pytest; the gate, check its exit code, never through a pipe) ·
`make dev` / `make dev-fixture` · `make seal` · `make eval` (SET=sealed at the gate; live, costs tokens) · `make ship`.
