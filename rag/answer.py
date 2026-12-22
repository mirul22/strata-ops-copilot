from rag.retrieve import Hit

# Off-topic questions topped out near 0.47 and on-topic ones started at 0.65
# (bge-small, 12 documents), so 0.60 sits in the gap.
THRESHOLD = 0.60
# A newer document only leads when it scores this close to the best hit, so a
# newer but unrelated chunk cannot win.
NEAR_TIE = 0.05
LEAD_WORDS = 80
REFUSAL = "I could not find this in the documents."
REFUSAL_MALAY = "Saya tidak menemui maklumat ini dalam dokumen."


def passing(hits: list[Hit], threshold: float = THRESHOLD) -> list[Hit]:
    return [h for h in hits if h.score >= threshold]


def order_by_recency(hits: list[Hit]) -> list[Hit]:
    """Near-ties go newest first; an empty date counts as oldest."""
    if not hits:
        return []
    best = max(h.score for h in hits)
    near = [h for h in hits if h.score >= best - NEAR_TIE]
    rest = [h for h in hits if h.score < best - NEAR_TIE]
    near.sort(key=lambda h: (h.date, h.score), reverse=True)
    rest.sort(key=lambda h: h.score, reverse=True)
    return near + rest


def format_citation(n: int, hit: Hit, newest_n: int | None = None) -> str:
    dated = f"dated {hit.date}" if hit.date else "undated"
    line = f"[{n}] {hit.file}, {hit.section or 'opening'}, page {hit.page}, {dated}"
    if newest_n is not None:
        line += f" (older than [{newest_n}], may be superseded)"
    return line


def lead_text(hit: Hit) -> str:
    words = hit.content.split()
    text = " ".join(words[:LEAD_WORDS])
    return text + " ..." if len(words) > LEAD_WORDS else text


def answer(hits: list[Hit], threshold: float = THRESHOLD) -> str:
    ordered = order_by_recency(passing(hits, threshold))
    if not ordered:
        return REFUSAL
    lead = ordered[0]
    sources = [
        format_citation(n, hit, 1 if n > 1 and hit.date < lead.date else None)
        for n, hit in enumerate(ordered, 1)
    ]
    return "\n".join(
        [f"{lead_text(lead)} [1]", "", "Sources:", *sources, "", "Not legal advice."]
    )
