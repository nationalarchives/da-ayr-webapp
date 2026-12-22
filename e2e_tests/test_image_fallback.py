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
        page.goto(f"{base_url}/record/{record_id}")
        fallback = page.locator("#image-fallback")
        expect(fallback).to_have_attribute("open", "")
        image = fallback.locator("img")
        expect(image).to_be_visible()
        expect(image).to_have_js_property("complete", True)
        page.wait_for_function(
            "() => document.querySelector('#image-fallback img').naturalWidth > 0"
        )
    finally:
        context.close()


def test_image_fallback_when_viewer_script_fails(aau_user_page: Page, base_url):
    browser = aau_user_page.context.browser
    context = browser.new_context(
        storage_state=aau_user_page.context.storage_state(),
        ignore_https_errors=True,
    )
    try:
        page = context.new_page()
        page.route(
            "https://cdn.jsdelivr.net/npm/universalviewer@4.2.0/dist/umd/UV.js",
            lambda route: route.abort(),
        )
        page.goto(f"{base_url}/record/5e1e2f6c-f6db-40fb-a83b-c2c33aaeb024")
        fallback = page.locator("#image-fallback")
        expect(fallback).to_have_attribute("open", "")
        image = fallback.locator("img")
        expect(image).to_be_visible()
        expect(image).to_have_js_property("complete", True)
        page.wait_for_function(
            "() => document.querySelector('#image-fallback img').naturalWidth > 0"
        )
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
        fallback = page.locator("#image-fallback")
        expect(fallback).not_to_have_attribute("open", "")
        expect(page.locator("#uv canvas").first).to_be_visible()
        fallback.locator("summary").click()
        expect(fallback.locator("img")).to_be_visible()
    finally:
        context.close()
