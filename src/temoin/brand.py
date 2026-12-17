"""The Le o marks as inline SVG, drawn from the brand kit's geometry (Témoin brand kit Le o, 2026-12-17).

The seal-o is a striped disc cut once, right of centre, at the evidence second; the cut is a real gap, so the mark
works on paper and on blue. Fill is currentColor: the mark takes the colour of the text around it.
"""

from __future__ import annotations


def seal_o(uid: str, *, small: bool = False) -> str:
    """The seal-o in its 100-wide box (viewBox 0 -24 100 124). Small: 5 bars 11 tall, for wordmarks under 125 px."""
    bars = [(4 + 20 * i, 11) for i in range(5)] if small else [(4 + 11 * i, 6) for i in range(9)]
    rects = "".join(
        f'<rect x="0" y="{y}" width="57" height="{h}"/><rect x="69" y="{y}" width="31" height="{h}"/>' for y, h in bars
    )
    return (
        f'<svg class="seal-o" viewBox="0 -24 100 124" aria-hidden="true" focusable="false">'
        f'<defs><clipPath id="disc-{uid}"><circle cx="50" cy="50" r="48"/></clipPath></defs>'
        f'<g fill="currentColor"><g clip-path="url(#disc-{uid})">{rects}</g>'
        f'<rect x="61.5" y="-14" width="3" height="112"/><circle cx="63" cy="-14" r="7"/></g></svg>'
    )


def wordmark(uid: str, *, small: bool = False, cls: str = "") -> str:
    """témoin with the seal-o in place of the o. Set in Fraunces 700; the size comes from the font-size around it."""
    return (
        f'<span class="wordmark {cls}" role="img" aria-label="Témoin">'
        f'<span aria-hidden="true">tém</span>{seal_o(uid, small=small)}<span aria-hidden="true">in</span></span>'
    )
