"""Decide whether a matched posting may interrupt the owner with a phone alert.

The catalog keeps every matched posting. An alert additionally needs a location
the saved preferences support and no definite rejection by the eligibility rules.
"""
from __future__ import annotations

from . import config, eligibility
from .discover.base import JobPosting


def allows(posting, profile) -> bool:
    """Unclear locations wait for review. Unstated experience alone does not."""
    if eligibility.assess(posting, profile, config.ELIGIBILITY).bucket == "rejected":
        return False
    return eligibility._location_ok(posting, profile)[0] == eligibility._OK


def from_row(row, company):
    """A queued row keeps the listing fields. It has no description."""
    return JobPosting(source=row["board"], company=company, title=row["title"],
                      location=row["location"], url=row["url"])


def still_allowed(row, company, profile) -> bool:
    """Recheck a row that a complete posting has already qualified.

    Only a definite rejection withdraws it. A location that the description
    settled would otherwise look unclear here.
    """
    posting = from_row(row, company)
    return eligibility.assess(posting, profile, config.ELIGIBILITY).bucket != "rejected"


def for_snapshot(board, company, raw, profile):
    """Screen against the same complete posting that the catalog will assess."""
    from .priority_prepare import _posting

    def screen(ident, observation):
        title, location, url, _, deadline = observation
        try:
            posting = _posting(board, company, raw[ident],
                               {"title": title, "url": url, "deadline": deadline})
        except (TypeError, ValueError, KeyError, AttributeError):
            posting = JobPosting(source=board, company=company, title=title,
                                 location=location, url=url)
        return allows(posting, profile)

    return screen
