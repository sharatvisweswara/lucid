"""Bounded source excerpts for a mixed-class summary, never extracted prose."""


def summary_input(text: str, report: dict, limit: int = 12000) -> tuple[str, dict]:
    if len(text) <= limit:
        return text, {"spans": [[0, len(text)]], "total": len(text), "partial": False}
    candidates = [(0, min(1800, len(text))), (max(0, len(text) - 1800), len(text))]
    # Round-robin selection keeps one large class from consuming every excerpt.
    groups = [item.get("objects", []) for item in report.get("extraction", {}).values()]
    for index in range(4):
        for group in groups:
            if index < len(group):
                item = group[index]
                quote = item["values"].get("evidence")
                if item.get("quote_supported") and quote:
                    start = text.find(quote)
                    if start >= 0:
                        candidates.append(
                            (max(0, start - 150), min(len(text), start + len(quote) + 150))
                        )
    for numerator in range(1, 5):
        center = len(text) * numerator // 5
        candidates.append((max(0, center - 900), min(len(text), center + 900)))

    def merge(spans):
        result = []
        for start, end in sorted(spans, key=lambda span: (span[0], span[1])):
            if result and start <= result[-1][1]:
                result[-1][1] = max(result[-1][1], end)
            else:
                result.append([start, end])
        return result

    def render(spans):
        return (
            "Source excerpts follow. Omitted content is not evidence of absence.\n\n"
            + "\n\n".join(
                f"[Source characters {start}:{end}]\n{text[start:end]}" for start, end in spans
            )
        )

    selected = []
    for start, end in candidates:
        end = min(end, start + 2200)
        proposed = merge([*selected, (start, end)])
        if len(render(proposed)) <= limit:
            selected = proposed
    value = render(selected)
    return value, {"spans": selected, "total": len(text), "partial": True}
