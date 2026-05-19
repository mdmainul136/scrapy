import os
import json
import subprocess
import sys
from datetime import datetime

# Set UTF-8 encoding for standard output to support emojis on Windows CMD/PowerShell
if sys.platform.startswith("win"):
    sys.stdout.reconfigure(encoding='utf-8')

# Files path setup
URLS_FILE = "urls.txt"
OUTPUT_JSON = os.path.join("output", "products.json")
HISTORY_JSON = os.path.join("output", "monitor_history.json")

# Ensure output directory exists
os.makedirs("output", exist_ok=True)

# Create a default urls.txt if it doesn't exist
if not os.path.exists(URLS_FILE):
    with open(URLS_FILE, "w", encoding="utf-8") as f:
        f.write("# Add Amazon URLs to monitor, one per line\n")
        f.write("https://www.amazon.com/dp/B08VDMRV7T?th=1\n")

def run_scrapy(url):
    print(f"\n🚀 Running real-time crawl for: {url} ...")
    # Command to crawl single url using virtual environment python
    python_exe = os.path.join("..", ".venv", "Scripts", "python.exe")
    if not os.path.exists(python_exe):
        python_exe = "python" # Fallback to global
        
    cmd = [python_exe, "-m", "scrapy", "crawl", "amazon", "-a", f"url={url}"]
    subprocess.run(cmd, check=True)

def load_data(filepath):
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_data(filepath, data):
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def format_price(p_str):
    try:
        return float(p_str.replace("$", "").replace(",", "").strip())
    except Exception:
        return None

def monitor():
    # 1. Read URLs to monitor
    with open(URLS_FILE, "r", encoding="utf-8") as f:
        urls = [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]

    if not urls:
        print("❌ No URLs found in urls.txt. Please add Amazon URLs to monitor.")
        return

    # Load old state
    old_history = load_data(HISTORY_JSON)
    # Convert old history to a dictionary indexed by variant ASIN for lightning fast lookup
    old_variants = {}
    for item in old_history:
        for var in item.get("variations", []):
            asin = var.get("variant_asin")
            if asin:
                old_variants[asin] = {
                    "price": var.get("price", ""),
                    "availability": var.get("availability", ""),
                    "color": var.get("color", ""),
                    "size": var.get("size", ""),
                    "parent_title": item.get("title", "")
                }

    # 2. Run Scraping for each URL
    # Delete the products.json output first to ensure fresh data
    if os.path.exists(OUTPUT_JSON):
        os.remove(OUTPUT_JSON)

    for url in urls:
        try:
            run_scrapy(url)
        except Exception as e:
            print(f"❌ Failed to crawl {url}: {e}")

    # 3. Load newly scraped data
    new_data = load_data(OUTPUT_JSON)
    if not new_data:
        print("❌ Scraping yielded no data. Aborting comparison.")
        return

    print("\n" + "="*80)
    print(f"📊 LIVE MONITORING DASHBOARD - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*80)

    changes_detected = False
    
    # 4. Compare and display changes
    for product in new_data:
        parent_title = product.get("title", "Unknown Product")
        print(f"\n📦 Product: {parent_title[:70]}...")
        
        for var in product.get("variations", []):
            asin = var.get("variant_asin")
            color = var.get("color", "")
            size = var.get("size", "")
            new_price_str = var.get("price", "")
            new_stock = var.get("availability", "Out of Stock")
            
            var_label = f"   🔹 [{asin}]"
            if color: var_label += f" Color: {color}"
            if size: var_label += f" Size: {size}"

            if asin in old_variants:
                old_var = old_variants[asin]
                old_price_str = old_var["price"]
                old_stock = old_var["availability"]
                
                # Check for changes
                price_changed = old_price_str != new_price_str
                stock_changed = old_stock != new_stock
                
                if price_changed or stock_changed:
                    changes_detected = True
                    print(var_label)
                    
                    if price_changed:
                        old_p = format_price(old_price_str)
                        new_p = format_price(new_price_str)
                        if old_p is not None and new_p is not None:
                            diff = new_p - old_p
                            if diff < 0:
                                print(f"      🟢 Price Dropped! {old_price_str} -> {new_price_str} (Saved ${abs(diff):.2f})")
                            else:
                                print(f"      🔴 Price Increased! {old_price_str} -> {new_price_str} (+${diff:.2f})")
                        else:
                            print(f"      ⚠️ Price Changed: {old_price_str} -> {new_price_str}")
                            
                    if stock_changed:
                        print(f"      ⚠️ Stock Status Changed: {old_stock} -> {new_stock}")
                else:
                    # No changes for this variant
                    print(f"{var_label} - Stable ({new_price_str} | {new_stock})")
            else:
                # Newly tracked variant
                changes_detected = True
                print(f"{var_label} - 🆕 Newly Tracked! Price: {new_price_str} | Stock: {new_stock}")

    if not changes_detected:
        print("\n✅ All prices and stock statuses are completely STABLE since last run.")

    # 5. Save the new scraped data as our new history baseline
    save_data(HISTORY_JSON, new_data)
    print("\n💾 Live history snapshot successfully saved to output/monitor_history.json")
    print("="*80 + "\n")

if __name__ == "__main__":
    monitor()
