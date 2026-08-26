"""Shared exception types for the search pipeline.

The UI needs to distinguish WHY a search failed (bad TwtAPI key vs LLM
provider issue vs genuinely empty market). Core raises ``SearchError`` with a
machine-readable ``stage`` so ``app.py`` can render the right message without
parsing log strings.
"""


class SearchError(RuntimeError):
    """A pipeline stage failed in a way the user should hear about.

    Args:
        stage: Which pipeline stage failed ('extract' | 'fetch' | 'classify').
        message: Human-friendly description (safe to show verbatim).
    """

    def __init__(self, stage: str, message: str):
        super().__init__(message)
        self.stage = stage
        self.message = message
