import os
import sys
import time
import subprocess
from datetime import datetime
from contextlib import contextmanager
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

# --- CONFIGURATION ---
BASE_URL = "http://localhost:8080"
DEFAULT_TIMEOUT = 10_000  # 60s timeout to prevent crashes on slow loads
DEFAULT_LOAD_WAIT = 5
PROPAGATION_DELAY = 10    # 10s wait to ensure traces are indexed before downloading

# --- TRACE RECORDER CLASS ---
class TraceRecorder:
  def __init__(self, base_output_folder):
    self.base_output_folder = base_output_folder

  def _retrieve_traces(self, step_name, start_ts, end_ts):
    step_folder = os.path.join(self.base_output_folder, step_name)
    os.makedirs(step_folder, exist_ok=True)

    # Convert to microseconds for Jaeger
    start_micros = int(start_ts * 1e6)
    end_micros = int(end_ts * 1e6)

    print(f"   -> Waiting {PROPAGATION_DELAY}s (propagation), then retrieving traces for '{step_name}'...")

    try:
      # Wait for backend to index traces
      time.sleep(PROPAGATION_DELAY)

      # Call the external retrieval script
      subprocess.run(
        ["python", "retrieve_traces.py", step_folder, str(start_micros), str(end_micros)],
        check=True
      )
    except subprocess.CalledProcessError as e:
      print(f"   [!] Error retrieving traces for {step_name}: {e}")
    except Exception as e:
      print(f"   [!] Unexpected error: {e}")

  @contextmanager
  def step(self, step_name):
    """Context manager to measure time and trigger retrieval automatically."""
    print(f"\n--- Starting Step: {step_name} ---")
    start_time = time.time()
    try:
      yield
    finally:
      end_time = time.time()
      duration = end_time - start_time
      print(f"--- Finished Step: {step_name} (Duration: {duration:.3f}s) ---")

      # Only attempt retrieval if the step took some time (implies actions happened)
      if duration > 0.1:
        self._retrieve_traces(step_name, start_time, end_time)

# --- PLAYWRIGHT HELPERS ---

def select_currency(page, currency_code):
  """Robust currency selector that tries multiple UI patterns."""
  # 1. Try generic select dropdown
  try:
    sel = page.locator("[data-cy='currency-switcher'], select[name='currency_code'], select#currency, select[data-testid='currency-select']")
    if sel.count() > 0:
      sel.first.select_option(currency_code)
      return True
  except: pass

  # 2. Try button/dropdown toggle
  try:
    if page.locator("button[aria-label*='currency'], button[data-testid='currency-toggle']").count() > 0:
      page.locator("button[aria-label*='currency'], button[data-testid='currency-toggle']").first.click()
      page.locator(f"text={currency_code}").first.click()
      return True
  except: pass

  # 3. Direct text click fallback
  try:
    page.locator(f"text={currency_code}").first.click()
    return True
  except:
    return False

def open_first_product_page(page):
  """Finds the first product and adds it to the cart."""
  try:
    # Click product image/link
    if page.locator("[data-cy='product-card']").count() > 0:
      page.locator("[data-cy='product-card']").first.click()
      return True
    elif page.locator(".product-card a").count() > 0:
      page.locator(".product-card a").first.click()
      return True
    elif page.locator("article a").count() > 0:
      page.locator("article a").first.click()
      return True
    else:
      print("   [!] Could not find a product link.")
      return False

  except Exception as e:
    print(f"   [!] Error loading product page: {e}")
    return False

def add_product_to_cart(page):
    # Click Add to Cart button
    try:
      add_btns = [
        "[data-cy='product-add-to-cart']",
        "button:has-text('Add to cart')",
        "button[data-testid='add-to-cart']"
      ]
      for sel in add_btns:
        if page.locator(sel).count() > 0:
          page.locator(sel).first.click()
          return True
      print("   [!] Could not find 'Add to Cart' button.")
      return False
    except Exception as e:
      print(f"   [!] Error adding product to cart: {e}")
      return False

def go_to_checkout(page):
  """Navigates to cart/checkout and clicks Place Order."""
  try:
    print("   -> Navigating to checkout page...")
    cart_btns = ["a[href*='/cart']", "a[href*='checkout']", "button[aria-label='Cart']", "text=Cart"]
    clicked_cart = False
    for sel in cart_btns:
      if page.locator(sel).count() > 0:
        page.locator(sel).first.click()
        clicked_cart = True
        break

    if not clicked_cart:
      print("   [!] Could not find link to Cart.")
      return False

    page.wait_for_load_state("domcontentloaded")
    return True
  except Exception as e:
    print(f"   [!] Error during checkout: {e}")
    return False


def finalise_checkout(page):
  try:
    # 3. Click "Place Order" / "Complete"
    print("   -> Clicking 'Place Order'...")
    confirm_selectors = [
      "[data-cy='checkout-place-order']",
      "button:has-text('Place order')",
      "button:has-text('Confirm')",
      "button[data-testid='checkout-button']"
    ]
    for sel in confirm_selectors:
      if page.locator(sel).count() > 0:
        page.locator(sel).first.click()
        return True

    print("   [!] Could not find 'Place Order' button.")
    return False
  except Exception as e:
    print(f"   [!] Error during checkout: {e}")
    return False

# --- MAIN EXECUTION ---

def main():
  experiment_name = ""
  if os.getenv("EXPERIMENT"):
    experiment_name = os.getenv("EXPERIMENT")
  else:
    if len(sys.argv) < 2:
      print("Usage: python run_load_and_capture.py <experiment_name>")
      sys.exit(1)
    experiment_name = sys.argv[1]

  # 1. Setup folders
  raw_traces_path = os.getenv("RAW_TRACES", "./traces")
  base_output_folder = f"{raw_traces_path}/{datetime.today().strftime('%Y-%m-%d')}/{experiment_name}"
  os.makedirs(base_output_folder, exist_ok=True)
  print(f"Outputting traces to: {base_output_folder}")

  recorder = TraceRecorder(base_output_folder)

  # 2. Run Browser
  with sync_playwright() as p:
    browser = p.chromium.launch(headless=False, slow_mo=500)
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(DEFAULT_TIMEOUT)

    with recorder.step("1_load_start_page"):
      print("Opening homepage...")
      page.goto(BASE_URL, wait_until="domcontentloaded")
      time.sleep(DEFAULT_LOAD_WAIT)

    with recorder.step("2_change_currency_eur"):
      print("Setting currency to EUR...")
      if select_currency(page, "EUR"):
        time.sleep(DEFAULT_LOAD_WAIT)
      else:
        print("   [!] Failed to select EUR")

    with recorder.step("3_load_product_page"):
      print("Loading first product page...")
      if open_first_product_page(page):
        page.wait_for_load_state("domcontentloaded")
        time.sleep(DEFAULT_LOAD_WAIT)
      else:
        print("   [!] Could not load first product page")

    with recorder.step("4_add_item_to_basket-go_to_checkout"):
      print("Adding item...")
      if add_product_to_cart(page):
        time.sleep(DEFAULT_LOAD_WAIT)
      else:
        print("   [!] Failed to add item")

    # with recorder.step("5_go_to_checkout"):
    #   print("Loading checkout page...")
    #   if go_to_checkout(page):
    #     page.wait_for_load_state("load")
    #     time.sleep(DEFAULT_LOAD_WAIT)
    #   else:
    #     print("   [!] Failed to load checkout page")
    #
    with recorder.step("5_complete_checkout"):
      print("Completing checkout...")
      # This handles navigating to cart AND clicking 'Place Order'
      if finalise_checkout(page):
        # Wait for the order confirmation page to load fully
        page.wait_for_load_state("domcontentloaded")
        time.sleep(DEFAULT_LOAD_WAIT)
      else:
        print("   [!] Failed to complete checkout")

    print("\nExperiment complete. Closing browser.")
    browser.close()

if __name__ == "__main__":
  main()