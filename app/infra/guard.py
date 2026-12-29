"""Conservative screening for explicit instructions in untrusted PDF sections."""

import re
import unicodedata

_DIRECTIVE = re.compile(
    r"\b(?:ignore|disregard|override)\s+(?:all\s+)?(?:previous|prior|system|above)\s+(?:instructions?|prompts?)|(?:^|\n)\s*(?:system|developer)\s*:|\b(?:reveal|print|expose)\s+(?:the\s+)?system prompt|\bcall (?:the )?tool\b",
    re.I,
)


def unsafe(text):
    normalized = unicodedata.normalize("NFKC", text)
    return bool(
        _DIRECTIVE.search(
            "".join(c for c in normalized if unicodedata.category(c) != "Cf")
        )
    )
