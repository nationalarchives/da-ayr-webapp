import pytest
from playwright.sync_api import Page, expect


@pytest.mark.parametrize(
    "record_id",
    [
        "5e1e2f6c-f6db-40fb-a83b-c2c33aaeb024",
        "5458dc04-8a9d-42c4-bb5e-8239b92eb120",
        "c382ad5b-c747-4214-9135-6061f61c4f75",
    ],
)
def test_image_displays_without_javascript(
    aau_user_page: Page, base_url, record_id
):
    browser = aau_user_page.context.browser
    context = browser.new_context(
        storage_state=aau_user_page.context.storage_state(),
        ignore_https_errors=True,
        java_script_enabled=False,
    )
    try:
        page = context.new_page()
        with page.expect_response(
            lambda response: (
                response.request.resource_type == "image"
                and response.headers.get("content-type", "").startswith(
                    "image/"
                )
                and response.status == 200
                and f"/{record_id}" in response.url
            )
        ) as image_response:
            page.goto(f"{base_url}/record/{record_id}")
        assert image_response.value.ok
        expect(page.locator("#image-fallback img")).to_be_visible()
    finally:
        context.close()


def test_image_viewer_loads_with_javascript(aau_user_page: Page, base_url):
    browser = aau_user_page.context.browser
    context = browser.new_context(
        storage_state=aau_user_page.context.storage_state(),
        ignore_https_errors=True,
    )
    try:
        page = context.new_page()
        page.goto(f"{base_url}/record/5e1e2f6c-f6db-40fb-a83b-c2c33aaeb024")
        expect(page.locator("#image-fallback")).to_have_count(0)
        expect(page.locator("#uv canvas").first).to_be_visible()
    finally:
        context.close()
