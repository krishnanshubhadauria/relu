"""
Nike Philippines Product Scraper - Memory Optimized Version
Scrapes ALL product details from https://www.nike.com/ph/w using Playwright
Handles pagination to load 2000+ products with memory optimization
"""

import asyncio
import csv
import random
import time
from datetime import datetime
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
import re
import os
import gc

# Configuration
BASE_URL = "https://www.nike.com/ph/w/seasonal-sale-lt4x"
OUTPUT_DIR = "/app/output"
MAIN_CSV = os.path.join(OUTPUT_DIR, "nike_products.csv")
TOP_20_CSV = os.path.join(OUTPUT_DIR, "top_20_rating_review.csv")
DELAY_MIN = 0.2
DELAY_MAX = 0.5
MAX_SCROLL_ITERATIONS = 300

# CSV Headers
CSV_HEADERS = [
    "Product_Url",
    "Product_Image_Url", 
    "Product_Tagging",
    "Product_Name",
    "Product_Description",
    "Available_Colors",
    "Original_Price",
    "Discount_Price",
    "Size_Available",
    "Vouchers",
    "Color_Shown",
    "Style_Code",
    "Rating_Score",
    "Review_Count"
]


def clean_price(price_str):
    """Extract numeric price from string"""
    if not price_str:
        return None
    numbers = re.findall(r'[\d,]+', str(price_str).replace(',', ''))
    if numbers:
        try:
            return float(numbers[0])
        except ValueError:
            return None
    return None


def extract_numeric_price(price_str):
    """Extract just the numeric value from price string"""
    if not price_str:
        return ""
    numbers = re.findall(r'[\d,]+', str(price_str))
    if numbers:
        return numbers[0].replace(',', '')
    return ""


def normalize_tagging(tag):
    """Normalize product tagging to uppercase format"""
    if not tag:
        return ""
    tag = tag.strip()
    tag_mapping = {
        'bestseller': 'BEST_SELLER',
        'best seller': 'BEST_SELLER',
        'recycled materials': 'SUSTAINABLE_MATERIALS',
        'sustainable materials': 'SUSTAINABLE_MATERIALS', 
        'member exclusive': 'MEMBER_EXCLUSIVE',
        'promo exclusion': 'PROMOS_EXCLUSION',
        'promos exclusion': 'PROMOS_EXCLUSION',
        'out of stock': 'OUT_OF_STOCK',
        'sold out': 'OUT_OF_STOCK',
        'just in': 'JUST_IN',
        'new': 'NEW',
        'highly rated': 'HIGHLY_RATED',
        'limited': 'LIMITED',
        'limited time offer': 'LIMITED_TIME_OFFER',
    }
    lower_tag = tag.lower()
    return tag_mapping.get(lower_tag, tag.upper().replace(' ', '_'))


class NikeScraper:
    def __init__(self):
        self.products = []
        self.seen_urls = set()
        self.empty_tagging_count = 0
        self.empty_discount_count = 0
        
    async def setup_browser(self):
        """Initialize Playwright browser with memory optimization"""
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=True,
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
                '--disable-gpu',
                '--single-process',
                '--no-zygote'
            ]
        )
        self.context = await self.browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        )
        self.page = await self.context.new_page()
        
    async def close_browser(self):
        """Close browser resources"""
        try:
            await self.browser.close()
            await self.playwright.stop()
        except:
            pass
        gc.collect()
        
    async def scroll_to_load_all(self):
        """Scroll to load all products with memory optimization"""
        print("Scrolling to load ALL products...")
        
        previous_count = 0
        no_change = 0
        expected_total = 2185
        
        # Get expected total
        try:
            title = await self.page.inner_text('h1')
            match = re.search(r'\((\d+)\)', title)
            if match:
                expected_total = int(match.group(1))
                print(f"  Expected total: {expected_total}")
        except:
            pass
        
        for i in range(MAX_SCROLL_ITERATIONS):
            # Scroll in increments to trigger lazy loading better
            current_height = await self.page.evaluate('document.body.scrollHeight')
            
            # Scroll to different positions
            for scroll_pos in [0.5, 0.75, 0.9, 1.0]:
                await self.page.evaluate(f'window.scrollTo(0, {int(current_height * scroll_pos)})')
                await asyncio.sleep(0.5)
            
            # Final scroll to absolute bottom
            await self.page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
            await asyncio.sleep(2)
            
            cards = await self.page.query_selector_all('.product-card')
            current = len(cards)
            
            if current != previous_count:
                print(f"  Products: {current}/{expected_total}")
                no_change = 0
            else:
                no_change += 1
            
            if current >= expected_total * 0.95 or no_change >= 30:
                break
                
            previous_count = current
            
            # Memory cleanup every 50 iterations
            if i % 50 == 0:
                gc.collect()
        
        print(f"  Final count: {current}")
        return current
    
    async def extract_all_products_from_listing(self):
        """Extract product info directly from listing page (memory efficient)"""
        products = []
        cards = await self.page.query_selector_all('.product-card')
        
        print(f"Extracting from {len(cards)} cards...")
        
        for i, card in enumerate(cards):
            try:
                product = {}
                
                # URL
                link = await card.query_selector('a')
                if link:
                    href = await link.get_attribute('href')
                    if href:
                        if not href.startswith('http'):
                            href = f"https://www.nike.com{href}"
                        product['Product_Url'] = href
                        
                        # Extract style code from URL
                        style_match = re.search(r'/([A-Z]{2,3}\d{3,5}-\d{3})$', href, re.IGNORECASE)
                        if style_match:
                            product['Style_Code'] = style_match.group(1).upper()
                
                if not product.get('Product_Url') or product['Product_Url'] in self.seen_urls:
                    continue
                self.seen_urls.add(product['Product_Url'])
                
                # Image
                img = await card.query_selector('img')
                if img:
                    product['Product_Image_Url'] = await img.get_attribute('src') or ''
                
                # Tagging
                tag_el = await card.query_selector('.product-card__messaging')
                if tag_el:
                    product['Product_Tagging'] = normalize_tagging(await tag_el.inner_text())
                
                # Name
                name_el = await card.query_selector('.product-card__title')
                if name_el:
                    product['Product_Name'] = (await name_el.inner_text()).strip()
                
                # Description
                desc_el = await card.query_selector('.product-card__subtitle')
                if desc_el:
                    product['Product_Description'] = (await desc_el.inner_text()).strip()
                
                # Colors
                color_el = await card.query_selector('.product-card__product-count')
                if color_el:
                    color_text = await color_el.inner_text()
                    color_match = re.search(r'(\d+)', color_text)
                    if color_match:
                        product['Available_Colors'] = color_match.group(1)
                
                # Prices & Vouchers
                price_el = await card.query_selector('.product-card__price')
                if price_el:
                    price_text = await price_el.inner_text()
                    prices = re.findall(r'₱[\d,]+', price_text)
                    if len(prices) >= 2:
                        product['Discount_Price'] = extract_numeric_price(prices[0])
                        product['Original_Price'] = extract_numeric_price(prices[1])
                    elif prices:
                        product['Original_Price'] = extract_numeric_price(prices[0])
                    
                    voucher_match = re.search(r'(\d+%\s*off)', price_text, re.IGNORECASE)
                    if voucher_match:
                        product['Vouchers'] = voucher_match.group(1)
                
                products.append(product)
                
                if (i + 1) % 200 == 0:
                    print(f"  Processed {i + 1}/{len(cards)}")
                    gc.collect()
                    
            except Exception as e:
                continue
        
        return products
    
    async def scrape_product_details_batch(self, products, batch_size=100):
        """Scrape product details in batches - faster with less details"""
        print(f"\nScraping details for {len(products)} products in batches of {batch_size}...")
        print("  (Getting sizes, color shown, ratings, reviews)")
        
        for batch_start in range(0, len(products), batch_size):
            batch = products[batch_start:batch_start + batch_size]
            batch_num = batch_start//batch_size + 1
            total_batches = (len(products) + batch_size - 1) // batch_size
            print(f"  Batch {batch_num}/{total_batches}: products {batch_start+1}-{min(batch_start+batch_size, len(products))}")
            
            for product in batch:
                if not product.get('Product_Url'):
                    continue
                    
                try:
                    detail_page = await self.context.new_page()
                    await detail_page.goto(product['Product_Url'], timeout=20000, wait_until='domcontentloaded')
                    await asyncio.sleep(0.3)
                    
                    page_text = await detail_page.evaluate('() => document.body.innerText')
                    
                    # Sizes - quick extraction
                    sizes = []
                    size_els = await detail_page.query_selector_all('input[name="skuAndSize"]:not([disabled])')
                    for el in size_els[:15]:
                        try:
                            id = await el.get_attribute('id')
                            if id:
                                label = await detail_page.query_selector(f'label[for="{id}"]')
                                if label:
                                    sizes.append((await label.inner_text()).strip())
                        except:
                            pass
                    product['Size_Available'] = ','.join(sizes) if sizes else ''
                    
                    # Color Shown
                    color_match = re.search(r'Colou?r\s*Shown[:\s]*([^\n]+)', page_text, re.IGNORECASE)
                    if color_match:
                        product['Color_Shown'] = color_match.group(1).strip()
                    
                    # Rating & Reviews
                    review_match = re.search(r'Reviews?\s*\((\d+)\)', page_text)
                    if review_match:
                        product['Review_Count'] = review_match.group(1)
                    else:
                        rev_match = re.search(r'(\d+)\s*Reviews?', page_text)
                        if rev_match:
                            product['Review_Count'] = rev_match.group(1)
                    
                    rating_match = re.search(r'(\d+\.?\d*)\s*[Ss]tars?', page_text)
                    if rating_match:
                        product['Rating_Score'] = rating_match.group(1)
                    
                    await detail_page.close()
                    
                except Exception as e:
                    pass
                    
            gc.collect()
            await asyncio.sleep(0.1)  # Small delay between batches
        
        return products
    
    async def scrape_all_products(self):
        """Main scraping function"""
        print(f"\n{'='*60}")
        print(f"Nike Philippines Scraper")
        print(f"URL: {BASE_URL}")
        print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'='*60}\n")
        
        await self.setup_browser()
        
        try:
            print("Step 1: Opening website...")
            await self.page.goto(BASE_URL, timeout=60000)
            await asyncio.sleep(3)
            
            # Dismiss popups
            try:
                ph_btn = await self.page.query_selector('button:has-text("Philippines")')
                if ph_btn:
                    await ph_btn.click()
                    await asyncio.sleep(1)
            except:
                pass
            
            print("\nStep 2: Loading all products...")
            await self.scroll_to_load_all()
            
            print("\nStep 3: Extracting product information...")
            self.products = await self.extract_all_products_from_listing()
            print(f"  Extracted {len(self.products)} unique products")
            
            print("\nStep 4: Scraping product details...")
            self.products = await self.scrape_product_details_batch(self.products)
            
        except Exception as e:
            print(f"Error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            await self.close_browser()
            
        return self.products
    
    def filter_valid_products(self):
        """Filter products with valid tagging and discount"""
        valid = []
        for p in self.products:
            tag = p.get('Product_Tagging', '').strip()
            discount = p.get('Discount_Price', '')
            
            if not tag:
                self.empty_tagging_count += 1
                continue
            if not discount:
                self.empty_discount_count += 1
                continue
            valid.append(p)
        return valid
    
    def save_to_csv(self, products, filepath):
        """Save products to CSV"""
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=CSV_HEADERS, extrasaction='ignore')
            writer.writeheader()
            for p in products:
                row = {h: p.get(h, '') for h in CSV_HEADERS}
                writer.writerow(row)
        print(f"Saved {len(products)} products to {filepath}")
    
    def print_top_10_expensive(self, products):
        """Print top 10 most expensive products"""
        print(f"\n{'='*60}")
        print("TOP 10 MOST EXPENSIVE PRODUCTS (by Discount Price)")
        print(f"{'='*60}\n")
        
        priced = [(p, clean_price(p.get('Discount_Price', ''))) for p in products]
        priced = [(p, pr) for p, pr in priced if pr]
        priced.sort(key=lambda x: x[1], reverse=True)
        
        for i, (p, price) in enumerate(priced[:10], 1):
            print(f"{i}. {p.get('Product_Name', 'Unknown')}")
            print(f"   Price: ₱{price:,.0f}")
            print(f"   URL: {p.get('Product_Url', '')}\n")
    
    def create_top_20_rating_review(self, products):
        """Create top 20 ranking by rating/review (Review Count > 150)"""
        print(f"\n{'='*60}")
        print("TOP 20 RANKING (Rating & Review Count > 150)")
        print(f"{'='*60}\n")
        
        def get_review(p):
            try:
                return int(re.findall(r'\d+', str(p.get('Review_Count', '0')))[0])
            except:
                return 0
        
        def get_rating(p):
            try:
                return float(re.findall(r'\d+\.?\d*', str(p.get('Rating_Score', '0')))[0])
            except:
                return 0.0
        
        eligible = [p for p in products if get_review(p) > 150]
        print(f"Products with Review Count > 150: {len(eligible)}")
        
        if not eligible:
            with open(TOP_20_CSV, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=['Rank'] + CSV_HEADERS)
                writer.writeheader()
            print(f"Saved empty file to {TOP_20_CSV}")
            return []
        
        eligible.sort(key=lambda p: (get_rating(p), get_review(p)), reverse=True)
        
        ranked = []
        rank = 1
        for i, p in enumerate(eligible[:20]):
            if i > 0:
                prev = eligible[i-1]
                if get_rating(p) != get_rating(prev) or get_review(p) != get_review(prev):
                    rank = i + 1
            p['Rank'] = rank
            ranked.append(p)
        
        with open(TOP_20_CSV, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=['Rank'] + CSV_HEADERS, extrasaction='ignore')
            writer.writeheader()
            for p in ranked:
                row = {'Rank': p['Rank']}
                row.update({h: p.get(h, '') for h in CSV_HEADERS})
                writer.writerow(row)
        
        print(f"Saved {len(ranked)} products to {TOP_20_CSV}")
        return ranked


async def main():
    scraper = NikeScraper()
    products = await scraper.scrape_all_products()
    
    print(f"\n{'='*60}")
    print("RESULTS")
    print(f"{'='*60}")
    print(f"Total scraped: {len(products)}")
    
    valid = scraper.filter_valid_products()
    
    print(f"\n*** Empty tagging: {scraper.empty_tagging_count} ***")
    print(f"*** Empty discount: {scraper.empty_discount_count} ***")
    print(f"*** Valid products: {len(valid)} ***")
    
    if valid:
        scraper.save_to_csv(valid, MAIN_CSV)
        scraper.print_top_10_expensive(valid)
        scraper.create_top_20_rating_review(valid)
    else:
        print("No valid products found")
    
    print(f"\n{'='*60}")
    print(f"COMPLETED: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Output: {OUTPUT_DIR}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    asyncio.run(main())
