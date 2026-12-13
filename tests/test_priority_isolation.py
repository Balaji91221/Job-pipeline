"""An unreadable description must not suppress the other drafts on this board."""

import pytest

from jobfinder import store
from .test_priority_prepare import JD, T, pilot, posting  # noqa: F401


@pytest.mark.parametrize("broken", [JD + "\x01", 45])
def test_malformed_description_does_not_block_the_next_role(pilot, broken):  # noqa: F811
    poll, messages, *_ = pilot
    assert poll(T, []) == 0
    assert poll(T + 900, [posting(1, jd=broken), posting(2)], "--send") == 0
    assert len(messages) == 2
    with store.session() as db:
        assert db.execute("SELECT count(*) FROM resume_versions").fetchone()[0] == 1
    assert poll(T + 1800, [posting(1), posting(2)], "--send") == 0
    assert len(messages) == 2
    with store.session() as db:
        assert db.execute("SELECT count(*) FROM resume_versions").fetchone()[0] == 2
