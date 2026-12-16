"""Interfaces for regulated filing providers."""

from datetime import date
from typing import Protocol

from finagent.filings.models import Filing


class FilingsProvider(Protocol):
    """Metadata and attachment access for one filing source."""

    def list_filings(
        self, isins: list[str], since: date, *, until: date | None = None
    ) -> list[Filing]:
        """Return supported filings for the supplied issuer ISINs."""
        ...

    def download(self, filing: Filing) -> Filing:
        """Download a filing attachment and return its updated metadata."""
        ...
