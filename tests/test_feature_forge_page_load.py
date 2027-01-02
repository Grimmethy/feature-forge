"""GET / serves the feature forge page with the page-load timing block and the existing scripts intact."""
from pathlib import Path

import pytest

from server.app import create_app


@pytest.fixture
def client(tmp_path: Path):
    return create_app(tmp_path).test_client()


def test_index_serves_feature_forge_page_with_timing_block(client):
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)

    # Feature forge markup is present.
    assert "<title>Feature Forge</title>" in body
    assert "<b>Feature Forge</b>" in body

    # All 16 script src tags remain (11 app scripts + 5 vendor/work-queue scripts).
    assert body.count("<script src=") == 16

    # Existing inline functions are unchanged.
    assert "async function api(url,opt)" in body
    assert "async function refreshCrit(slug)" in body

    # Page-load timing block.
    assert "getEntriesByType('navigation')" in body
    assert "[feature-forge-page-load]" in body


def test_timing_block_is_after_the_app_script(client):
    body = client.get("/").get_data(as_text=True)
    assert body.index("async function refreshCrit(slug)") < body.index("[feature-forge-page-load]")
