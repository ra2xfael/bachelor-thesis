# otel_demo_checkout.py
import os

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
import time

# Config: set base_url to the address where your OpenTelemetry demo frontend is reachable.
# By default many docs show exposing the frontend on http://localhost:8080 when you port-forward.
BASE_URL = "http://localhost:8080"
# Increase timeout if your demo is slow to start/responsive
DEFAULT_LOAD_WAIT = 20

DEFAULT_TIMEOUT = 10_000  # milliseconds

def safe_click(page, selector_or_text, by_text=False, timeout=DEFAULT_TIMEOUT):
  """Try clicking by selector first, then by text if requested."""
  try:
    if by_text:
      page.locator(f"text={selector_or_text}").first.wait_for(state="visible", timeout=timeout)
      page.locator(f"text={selector_or_text}").first.click(timeout=timeout)
    else:
      page.locator(selector_or_text).first.wait_for(state="visible", timeout=timeout)
      page.locator(selector_or_text).first.click(timeout=timeout)
    return True
  except PWTimeout:
    return False

def select_currency(page, currency_code):
  """
  Attempt several common patterns for a currency selector that the demo uses.
  The demo's frontend is a Next.js app with a currency selector: this tries a few approaches
  so the script is robust to small markup changes.
  """
  # 1) Try a <select> element (common)
  try:
    sel = page.locator("select[name='currency_code'], select#currency, select[data-testid='currency-select']")
    if sel.count() > 0:
      sel.first.select_option(currency_code)
      return True
  except Exception:
    pass

  # 2) Try a dropdown with visible choices (button that opens list)
  try:
    # Click any button or visible control that looks like a currency opener
    if page.locator("button[aria-label*='currency'], button[data-testid='currency-toggle']").count() > 0:
      page.locator("button[aria-label*='currency'], button[data-testid='currency-toggle']").first.click()
      page.locator(f"text={currency_code}").first.click()
      return True
  except Exception:
    pass

  # 3) Click a visible element whose text is the currency code (fallback)
  try:
    page.locator(f"text={currency_code}").first.click()
    return True
  except Exception:
    return False

def add_first_product_to_cart(page):
  """
  Navigate to the first product page and add it to the cart.
  """
  try:
    # Click the first product card / link
    product_link_selectors = [
      "[data-cy='product-card']",
      "article a",          # common semantic markup
      ".product-card a",    # class-based product card
      ".product a",         # generic product link
      "[data-cy='product-card']"
    ]
    clicked = False
    for sel in product_link_selectors:
      if page.locator(sel).count() > 0:
        page.locator(sel).first.click()
        clicked = True
        break

    if not clicked:
      print("No product links found on the landing page.")
      return False

    # Wait for the product page to fully load
    page.wait_for_load_state("load")
    time.sleep(DEFAULT_LOAD_WAIT)

    # Try clicking the "Add to cart" button on the product page
    add_selectors = [
      '[data-cy="product-add-to-cart"]',
      "button:has-text('Add to cart')",
      "button[data-testid='add-to-cart']",
      "button.add-to-cart",
      "input[type='submit'][value*='Add']"
    ]
    for sel in add_selectors:
      print(sel)
      if page.locator(sel).count() > 0:
        page.locator(sel).first.click()
        return True
      print(page.locator(sel).count())

    print("Could not find 'Add to cart' button on the product page.")
    return False

  except Exception as e:
    print(f"Error adding product to cart: {e}")
    return False


def go_to_checkout(page):
  # Try clicking cart icon/link
  cart_selectors = [
    "a:has-text('Cart')",
    "a[href*='/cart']",
    "a[href*='checkout']",
    "button[aria-label='Cart']",
    "text=Cart"
  ]
  for sel in cart_selectors:
    print(f"Sel {sel}")
    if safe_click(page, sel, by_text=sel.startswith("text=")):
      print("Clicked")
      page.wait_for_load_state("load")
      time.sleep(1)
      print("Checkout loaded")
      # If multiple flows, attempt clicking "Checkout" on the cart page
      if page.locator("text=Checkout").count() > 0:
        safe_click(page, "text=Checkout", by_text=True)
      print("Checkout page clicked")
      return True
  return False

def finalize_checkout(page):
  """
  On the checkout page, attempt to change currency to USD (if available), then complete checkout.
  """

  # Try clicking final checkout/confirm button
  confirm_selectors = [
    "[data-cy='checkout-place-order']",
    "button:has-text('Place order')",
    "button:has-text('Confirm')",
    "button:has-text('Checkout')",
    "button[data-testid='checkout-button']",
    "input[type='submit'][value*='Checkout']"
  ]
  for sel in confirm_selectors:
    try:
      if page.locator(sel).count() > 0:
        page.locator(sel).first.click()
        return True
    except Exception:
      continue

  # As a fallback, try any button with text 'Pay' or 'Complete'
  for text in ("Pay", "Complete", "Place order", "Confirm"):
    try:
      if page.locator(f"text={text}").count() > 0:
        page.locator(f"text={text}").first.click()
        return True
    except Exception:
      continue

  return False

def main():
  with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)  # set headless=True if you don't want a browser UI
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(DEFAULT_TIMEOUT)

    print(f"Opening demo front page at {BASE_URL} ...")
    page.goto(BASE_URL, wait_until="load")

    # 1) Ensure start page loaded
    print("Waiting for main content...")
    try:
      page.locator("main, #root, [data-testid='product-list'], .product-list").first.wait_for(state="visible", timeout=DEFAULT_TIMEOUT)
    except PWTimeout:
      print("Main content did not appear quickly; continuing anyway (script will try to operate).")

    # 2) Select EUR as currency on start page
    print("Selecting EUR as currency on the start page...")
    if not select_currency(page, "EUR"):
      print("Could not find a currency control or EUR option automatically. You may need to adapt selectors.")
    else:
      print("Selected EUR.")

    # allow UI to update prices if necessary
    time.sleep(DEFAULT_LOAD_WAIT)

    # 3) Add an item to its basket
    print("Adding first product to the cart...")
    if not add_first_product_to_cart(page):
      print("Failed to add product automatically — check the page structure or update selectors in the script.")
      browser.close()
      return
    print("Added product to cart.")

    time.sleep(DEFAULT_LOAD_WAIT)

    # 4) Changing currency to usd
    print("Selecting USD as currency during checkout...")
    if not select_currency(page, "USD"):
      print("Could not find a currency control or EUR option automatically. You may need to adapt selectors.")
    else:
      print("Selected USD.")

    time.sleep(DEFAULT_LOAD_WAIT)

    # 5) Change currency to USD on checkout and complete checkout
    print("Finalizing checkout...")
    if not finalize_checkout(page):
      print("Failed to find/press the final checkout button. You may need to adapt selectors.")
    else:
      print("Checkout button clicked — flow complete (or submitted).")

    time.sleep(DEFAULT_LOAD_WAIT)

    # For debugging: pause so you can inspect final page
    print("Done. Leaving the browser open for manual inspection for 10 seconds...")
    time.sleep(1)

    browser.close()

if __name__ == "__main__":
  main()
