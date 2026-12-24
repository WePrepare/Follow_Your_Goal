"""Words and numbers (24 Dec audit, A07): "1 competency", never "1 competencies".

The same rule as Platform_Core's `count` in the browser, for the sentences this module writes itself
(Rovix relays some of them as toasts).
"""


def count(n: int, one: str, many: str | None = None) -> str:
    """The count and its noun: ``count(1, "topic")`` is "1 topic", ``count(3, "topic")`` "3 topics"."""
    return f"{n} {one if n == 1 else (many or one + 's')}"
