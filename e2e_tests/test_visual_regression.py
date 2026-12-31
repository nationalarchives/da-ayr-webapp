import pytest
from playwright.sync_api import Page, expect

from .utils.assertions import assert_matches_snapshot

VIEWPORTS = {
    "desktop": {"width": 1280, "height": 1024},
    "mobile": {"width": 390, "height": 1024},
}

PAGES = [
    ("/how-to-use-this-service", "how_to_use_this_service"),
    ("/terms-of-use", "terms_of_use"),
    ("/privacy", "privacy"),
    ("/cookies", "cookies"),
    ("/accessibility", "accessibility"),
    ("/signed-out", "signed_out"),
    ("/", "start"),
    ("/browse", "browse"),
    (
        "/browse/transferring_body/8ccc8cd1-c0ee-431d-afad-70cf404ba337",
        "browse_transferring_body",
    ),
    (
        "/browse/series/93ed0101-2318-45ab-8730-c681958ded7e",
        "browse_series",
    ),
    (
        "/browse/consignment/2fd4e03e-5913-4c04-b4f2-5a823fafd430",
        "browse_consignment",
    ),
    ("/search/results?query=a", "search_results"),
    ("/record/123e4567-e89b-12d3-a456-426614174000", "record"),
    (
        "/record/5e1e2f6c-f6db-40fb-a83b-c2c33aaeb024",
        "record_single_restriction",
    ),
    ("/does-not-exist-404", "404"),
]


@pytest.mark.parametrize(
    "snapshot_device,suffix",
    [("desktop", ""), ("mobile", "_mobile")],
)
@pytest.mark.parametrize("url,file_stem", PAGES)
def test_css_no_visual_regression(
    url: str,
    file_stem: str,
    snapshot_device: str,
    suffix: str,
    aau_user_page: Page,
    browser_name: str,
):
    aau_user_page.set_viewport_size(VIEWPORTS[snapshot_device])
    aau_user_page.goto(url, wait_until="load")
    snapshot = aau_user_page.screenshot(
        full_page=True, type="png", animations="disabled"
    )
    assert_matches_snapshot(
        snapshot,
        device=snapshot_device,
        page_name=f"{browser_name}-{file_stem}{suffix}.png",
    )


@pytest.mark.parametrize(
    "snapshot_device,suffix",
    [("desktop", ""), ("mobile", "_mobile")],
)
def test_css_no_visual_regression_record_js_enabled(
    aau_user_page: Page,
    base_url: str,
    browser_context_args: dict,
    browser_name: str,
    snapshot_device: str,
    suffix: str,
):
    context = aau_user_page.context.browser.new_context(
        **{
            **browser_context_args,
            "storage_state": aau_user_page.context.storage_state(),
            "viewport": VIEWPORTS[snapshot_device],
            "java_script_enabled": True,
        }
    )
    try:
        page = context.new_page()
        page.goto(
            f"{base_url}/record/123e4567-e89b-12d3-a456-426614174000",
            wait_until="load",
        )
        expect(page.locator('#uv[data-uv-ready="true"]')).to_be_visible()

        snapshot = page.screenshot(full_page=True, type="png")
        assert_matches_snapshot(
            snapshot,
            device=snapshot_device,
            page_name=f"{browser_name}-record_js_on{suffix}.png",
        )
    finally:
        context.close()
