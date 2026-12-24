import re

import httpx
from playwright.sync_api import Page, expect

from conftest import API, PASSWORD


def test_guest_can_browse_and_watch(page: Page):
    page.goto("/")
    expect(page.get_by_role("region", name="Ready to watch")).to_be_visible()
    expect(page.get_by_role("region", name="Waiting to be dreamed")).to_be_visible()
    page.get_by_role("region", name="Ready to watch").get_by_test_id("title-card").filter(has_text="Dusk Drift").click()
    expect(page).to_have_url(re.compile(r"/title/dusk-drift$"))
    player = page.get_by_test_id("player")
    player.evaluate("v => { v.muted = true; return v.play(); }")
    page.wait_for_function("document.querySelector('[data-testid=player]').currentTime > 0.5", timeout=8000)
    # Seeking works (needs Range support all the way through).
    player.evaluate("v => { v.currentTime = 6; }")
    page.wait_for_function("document.querySelector('[data-testid=player]').currentTime > 5.5", timeout=5000)


def test_concept_page_shows_the_prompt(page: Page):
    page.goto("/title/cat-bakery-paris")
    expect(page.locator(".player-dream").get_by_text("not dreamed yet")).to_be_visible()
    expect(page.get_by_text(re.compile("cat in a small apron"))).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("Dream it"))).to_be_disabled()


def test_list_button_sends_guests_to_signup_and_back(page: Page, new_email):
    page.goto("/title/tea-robot")
    page.get_by_role("button", name="+ My list").click()
    expect(page).to_have_url(re.compile(r"/login\?next=/title/tea-robot$"))
    page.get_by_role("link", name="Make an account").click()
    # Wait for the sign-up page itself. On a slow machine the login page (which
    # also has an Email box) is still on screen for a moment after the click,
    # and typing into it would be lost when the sign-up page replaces it.
    expect(page.get_by_role("heading", name="Make an account")).to_be_visible()
    page.get_by_label("Email").fill(new_email)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign up").click()
    expect(page).to_have_url(re.compile(r"/title/tea-robot$"))
    page.get_by_role("button", name="+ My list").click()
    expect(page.get_by_role("button", name="✓ On my list")).to_be_visible()
    page.reload()
    expect(page.get_by_role("button", name="✓ On my list")).to_be_visible()


def test_watchlist_page_and_home_row(signed_in: Page):
    page = signed_in
    for slug in ["into-the-spiral", "paper-boat"]:
        page.goto(f"/title/{slug}")
        page.get_by_role("button", name="+ My list").click()
        expect(page.get_by_role("button", name="✓ On my list")).to_be_visible()
    page.get_by_role("link", name="My list", exact=True).click()
    expect(page.get_by_test_id("title-card")).to_have_count(2)
    expect(page.get_by_test_id("title-card").first).to_contain_text("Paper Voyage")  # newest first
    page.goto("/")
    expect(page.get_by_role("region", name="My list").get_by_test_id("title-card")).to_have_count(2)


def test_search_as_you_type(page: Page):
    page.goto("/")
    box = page.get_by_label("Search")
    box.fill("bak")
    expect(page).to_have_url(re.compile(r"/search\?q=bak$"))
    expect(page.get_by_test_id("title-card")).to_have_count(1)
    expect(page.get_by_test_id("title-card")).to_contain_text("The Tiny Bakery")
    box.fill("triangles")
    expect(page.get_by_test_id("title-card")).to_contain_text("Triangle Garden")
    box.fill("zzqqxx")
    expect(page.get_by_text("Nothing matches yet")).to_be_visible()


def test_logout_and_wrong_password(signed_in: Page, new_email):
    page = signed_in
    page.get_by_role("button", name="Log out").click()
    page.goto("/watchlist")
    expect(page).to_have_url(re.compile(r"/login\?next=/watchlist$"))
    expect(page.get_by_role("heading", name="Welcome back")).to_be_visible()
    page.get_by_label("Email").fill(new_email)
    page.get_by_label("Password").fill("not my password")
    page.get_by_role("button", name="Log in").click()
    expect(page.locator("p.error")).to_have_text("Email or password is incorrect.")
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Log in").click()
    expect(page).to_have_url(re.compile(r"/watchlist$"))


def test_assistant_changes_show_up_live(signed_in: Page):
    """The demo: an AI assistant (here, a plain HTTP client with the same
    token the MCP server would use) adds a title, and the open page updates
    without a reload."""
    page = signed_in
    page.get_by_role("link", name="Assistant").click()
    page.get_by_role("button", name="Make token").click()
    token = page.get_by_test_id("fresh-token").locator("code").inner_text()
    assert token.startswith("dfk_")
    expect(page.locator("table.tokens tbody tr")).to_have_count(1)

    page.get_by_role("link", name="My list", exact=True).click()
    expect(page.get_by_text("Nothing here yet")).to_be_visible()
    page.wait_for_timeout(500)  # let the live connection open

    bot = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"})
    assert bot.put("/api/watchlist/cat-bakery-paris").status_code == 204
    expect(page.get_by_test_id("toast")).to_have_text('Your assistant added "The Tiny Bakery" to your list')
    expect(page.get_by_test_id("title-card")).to_have_count(1)

    assert bot.delete("/api/watchlist/cat-bakery-paris").status_code == 204
    expect(page.get_by_text("Nothing here yet")).to_be_visible()

    # Revoking the token cuts the assistant off.
    page.get_by_role("link", name="Assistant").click()
    page.get_by_role("button", name="Revoke").click()
    expect(page.locator("table.tokens")).to_have_count(0)
    assert bot.get("/api/watchlist").status_code == 401


def test_phone_layout(page: Page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("/")
    expect(page.get_by_role("link", name="Sign up")).to_be_visible()
    expect(page.get_by_label("Search")).to_be_visible()
    expect(page.get_by_role("region", name="Ready to watch")).to_be_visible()
