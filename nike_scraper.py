"""
Nike Philippines Product Scraper
Scrapes product details from https://www.nike.com/ph/w using Playwright
Stores valid products in CSV and performs analytical operations
"""

import asyncio
import csv
import random
import time
from datetime import datetime
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
import pandas as pd
import re
import os

# Configuration
BASE_URL = "https://www.nike.com/ph/w"
# Alternative URLs with more products:
# - https://www.nike.com/ph/w/sale-3yaep
# - https://www.nike.com/ph/w/shoes-y7ok
# - https://www.nike.com/ph/w/mens-shoes-nik1zy7ok
OUTPUT_DIR = "/app/output"
MAIN_CSV = os.path.join(OUTPUT_DIR, "nike_products.csv")
TOP_20_CSV = os.path.join(OUTPUT_DIR, "top_20_rating_review.csv")
DELAY_MIN = 1.5  # Minimum delay between requests (seconds)
DELAY_MAX = 3.0  # Maximum delay between requests (seconds)
MAX_PRODUCTS = None  # Set to a number to limit products scraped (None = all)

# CSV Headers
CSV_HEADERS = [
    "Product_URL",
    "Product_Image_URL",
    "Product_Tagging",
    "Product_Name",
    "Product_Description",
    "Original_Price",
    "Discount_Price",
    "Sizes_Available",
    "Vouchers",
    "Available_Colors",
    "Color_Shown",
    "Style_Code",
    "Rating_Score",
    "Review_Count"
]


def random_delay():
    """Add random delay to avoid rate limiting"""
    delay = random.uniform(DELAY_MIN, DELAY_MAX)
    time.sleep(delay)


def clean_price(price_str):
    """Extract numeric price from string like '₱5,999' -> 5999"""
    if not price_str:
        return None
    # Remove currency symbols and commas, extract numbers
    numbers = re.findall(r'[\d,]+(?:\.\d+)?', price_str.replace(',', ''))
    if numbers:
        try:
            return float(numbers[0].replace(',', ''))
        except ValueError:
            return None
    return None


def extract_review_count(review_str):
    """Extract review count from string like '(150)' or '150 Reviews'"""
    if not review_str:
        return 0
    numbers = re.findall(r'\d+', str(review_str))
    if numbers:
        return int(numbers[0])
    return 0


def extract_rating(rating_str):
    """Extract rating score from string"""
    if not rating_str:
        return 0.0
    try:
        # Try to find a decimal number
        numbers = re.findall(r'\d+\.?\d*', str(rating_str))
        if numbers:
            return float(numbers[0])
    except ValueError:
        pass
    return 0.0


class NikeScraper:
    def __init__(self):
        self.products = []
        self.seen_urls = set()
        self.empty_tagging_count = 0
        self.empty_discount_count = 0
        
    async def setup_browser(self):
        """Initialize Playwright browser"""
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=True,
            args=['--no-sandbox', '--disable-setuid-sandbox']
        )
        self.context = await self.browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        self.page = await self.context.new_page()
        
    async def close_browser(self):
        """Close browser resources"""
        await self.browser.close()
        await self.playwright.stop()
        
    async def scroll_to_load_all(self):
        """Scroll down the page to load all products (lazy loading/pagination)"""
        print("Scrolling to load all products...")
        
        previous_product_count = 0
        scroll_attempts = 0
        max_scroll_attempts = 100  # Safety limit for very large catalogs
        no_change_count = 0
        
        while scroll_attempts < max_scroll_attempts:
            # Scroll to bottom gradually
            await self.page.evaluate("""
                window.scrollTo({
                    top: document.body.scrollHeight,
                    behavior: 'smooth'
                });
            """)
            await asyncio.sleep(2.5)
            
            # Check for "Load More" or pagination buttons
            load_more_selectors = [
                'button[data-testid="load-more-btn"]',
                'button:has-text("Load More")',
                '.load-more-button',
                '[data-component="load-more"]',
                'a[aria-label="Next"]',
                '.pagination-next'
            ]
            
            for selector in load_more_selectors:
                try:
                    load_more = await self.page.query_selector(selector)
                    if load_more:
                        is_visible = await load_more.is_visible()
                        if is_visible:
                            await load_more.click()
                            print(f"  Clicked load more button")
                            await asyncio.sleep(3)
                            break
                except Exception:
                    pass
            
            # Count current products
            current_products = await self.page.query_selector_all('.product-card, [data-testid="product-card"]')
            current_count = len(current_products)
            
            print(f"  Products loaded: {current_count}")
            
            if current_count == previous_product_count:
                no_change_count += 1
                if no_change_count >= 5:  # No new products after 5 attempts
                    break
            else:
                no_change_count = 0
                
            previous_product_count = current_count
            scroll_attempts += 1
            
        print(f"Finished loading - Total products visible: {previous_product_count}")
        
    async def get_product_cards(self):
        """Get all product card elements from the page"""
        # Wait for product grid to load
        await self.page.wait_for_selector('.product-card, [data-testid="product-card"], .product-grid__items', timeout=30000)
        
        # Common selectors for Nike product cards
        selectors = [
            '.product-card',
            '[data-testid="product-card"]',
            '.product-grid__card',
            'div[data-qa="product-card"]',
            '.product-card__body'
        ]
        
        for selector in selectors:
            cards = await self.page.query_selector_all(selector)
            if cards:
                print(f"Found {len(cards)} product cards using selector: {selector}")
                return cards
                
        return []
    
    async def extract_product_list_info(self, card):
        """Extract basic product info from product card on listing page"""
        product = {}
        
        try:
            # Product URL
            link = await card.query_selector('a[href*="/t/"], a[href*="/product/"]')
            if link:
                href = await link.get_attribute('href')
                if href:
                    if not href.startswith('http'):
                        href = f"https://www.nike.com{href}"
                    product['Product_URL'] = href
            
            # Product Image URL
            img = await card.query_selector('img')
            if img:
                src = await img.get_attribute('src')
                if not src:
                    src = await img.get_attribute('data-src')
                product['Product_Image_URL'] = src or ''
            
            # Product Tagging (e.g., "Sustainable Materials", "Just In", "Best Seller")
            tagging_selectors = [
                '.product-card__messaging',
                '[data-testid="product-card__messaging"]',
                '.product-card__badge',
                '.product-card__label',
                '.wall-product-card__label'
            ]
            for sel in tagging_selectors:
                tag_el = await card.query_selector(sel)
                if tag_el:
                    product['Product_Tagging'] = (await tag_el.inner_text()).strip()
                    break
            
            # Product Name
            name_selectors = [
                '.product-card__title',
                '[data-testid="product-card__title"]',
                '.product-card__name',
                'h2', 'h3'
            ]
            for sel in name_selectors:
                name_el = await card.query_selector(sel)
                if name_el:
                    product['Product_Name'] = (await name_el.inner_text()).strip()
                    break
                    
            # Product Description/Subtitle
            desc_selectors = [
                '.product-card__subtitle',
                '[data-testid="product-card__subtitle"]',
                '.product-card__info'
            ]
            for sel in desc_selectors:
                desc_el = await card.query_selector(sel)
                if desc_el:
                    product['Product_Description'] = (await desc_el.inner_text()).strip()
                    break
                    
            # Prices
            price_selectors = [
                '.product-card__price',
                '[data-testid="product-card__price"]',
                '.product-price'
            ]
            for sel in price_selectors:
                price_el = await card.query_selector(sel)
                if price_el:
                    price_text = await price_el.inner_text()
                    # Parse original and discount prices
                    prices = re.findall(r'₱[\d,]+(?:\.\d+)?', price_text)
                    if len(prices) >= 2:
                        product['Discount_Price'] = prices[0]
                        product['Original_Price'] = prices[1]
                    elif len(prices) == 1:
                        product['Original_Price'] = prices[0]
                    break
                    
            # Color count
            color_selectors = [
                '.product-card__product-count',
                '[data-testid="product-card__product-count"]'
            ]
            for sel in color_selectors:
                color_el = await card.query_selector(sel)
                if color_el:
                    product['Available_Colors'] = (await color_el.inner_text()).strip()
                    break
                    
        except Exception as e:
            print(f"Error extracting product list info: {e}")
            
        return product
    
    async def scrape_product_detail(self, product_url):
        """Scrape detailed product information from individual product page"""
        detail = {
            'Sizes_Available': '',
            'Vouchers': '',
            'Color_Shown': '',
            'Style_Code': '',
            'Rating_Score': '',
            'Review_Count': ''
        }
        
        try:
            # Open new page for product detail
            detail_page = await self.context.new_page()
            await detail_page.goto(product_url, timeout=60000, wait_until='domcontentloaded')
            await asyncio.sleep(3)
            
            # Wait for product content
            try:
                await detail_page.wait_for_selector('.product-info, #pdp_product_title, [data-testid="product-title"], h1', timeout=15000)
            except PlaywrightTimeout:
                pass
            
            # Get Product Tagging from detail page (more reliable)
            tagging_detail_selectors = [
                '.product-tag',
                '[data-testid="product-tag"]',
                '.headline-5.pb3-sm',
                '.ncss-base.pb3-sm',
                'p.css-1y6fyyc',  # Nike's product label class
                '[data-testid="product-sustainability"]'
            ]
            for sel in tagging_detail_selectors:
                tag_el = await detail_page.query_selector(sel)
                if tag_el:
                    tag_text = (await tag_el.inner_text()).strip()
                    if tag_text:
                        detail['Product_Tagging_Detail'] = tag_text
                    break
            
            # Sizes Available - try multiple approaches
            sizes = []
            
            # Method 1: Get from size selector grid
            size_grid = await detail_page.query_selector_all('[data-testid="size-selector-grid"] input, .size-guide-picker input')
            if size_grid:
                for input_el in size_grid:
                    is_disabled = await input_el.get_attribute('disabled')
                    if not is_disabled:
                        # Get the label text
                        input_id = await input_el.get_attribute('id')
                        if input_id:
                            label = await detail_page.query_selector(f'label[for="{input_id}"]')
                            if label:
                                size_text = await label.inner_text()
                                if size_text:
                                    sizes.append(size_text.strip())
            
            # Method 2: Try button-based size selectors
            if not sizes:
                size_buttons = await detail_page.query_selector_all('[data-testid="available-size"], button[aria-label*="Size"]')
                for btn in size_buttons:
                    text = await btn.inner_text()
                    if text:
                        sizes.append(text.strip())
                        
            # Method 3: Generic approach - look for size-related labels
            if not sizes:
                all_labels = await detail_page.query_selector_all('label')
                for label in all_labels:
                    text = await label.inner_text()
                    # Filter for size-like labels (US X, EU X, etc.)
                    if text and re.match(r'^(US|EU|UK)\s*[\d\.]+', text.strip()):
                        sizes.append(text.strip())
                        
            detail['Sizes_Available'] = ', '.join(sizes) if sizes else ''
            
            # Vouchers/Promotions
            voucher_selectors = [
                '.promo-message',
                '[data-testid="promo-message"]',
                '.product-promo',
                '.member-exclusive',
                '[data-testid="member-benefits"]',
                '.css-1rpb54a'  # Nike promo class
            ]
            vouchers = []
            for sel in voucher_selectors:
                voucher_els = await detail_page.query_selector_all(sel)
                for v_el in voucher_els:
                    v_text = await v_el.inner_text()
                    if v_text:
                        vouchers.append(v_text.strip())
            detail['Vouchers'] = '; '.join(vouchers) if vouchers else ''
            
            # Get full page text for parsing Color Shown and Style Code
            page_text = await detail_page.evaluate('() => document.body.innerText')
            
            # Color Shown - look for pattern
            color_match = re.search(r'Colou?r\s*Shown[:\s]*([^\n]+)', page_text, re.IGNORECASE)
            if color_match:
                detail['Color_Shown'] = color_match.group(1).strip()
            
            # Style Code - look for pattern (typically alphanumeric like "FD2722-501")
            style_match = re.search(r'Style[:\s]*([A-Z]{2,3}[\d]{3,4}[-\s]?[\d]{3})', page_text, re.IGNORECASE)
            if style_match:
                detail['Style_Code'] = style_match.group(1).strip()
            else:
                # Alternative: Extract from URL
                url_style_match = re.search(r'/([A-Z]{2,3}\d{3,4}-\d{3})$', product_url, re.IGNORECASE)
                if url_style_match:
                    detail['Style_Code'] = url_style_match.group(1).upper()
            
            # Rating and Review Count
            # Look for star rating elements
            rating_container = await detail_page.query_selector('[data-testid="review-summary"], .reviews-summary, [aria-label*="star"], .star-rating')
            if rating_container:
                rating_text = await rating_container.inner_text()
                # Extract rating score (e.g., "4.5")
                rating_match = re.search(r'(\d+\.?\d*)\s*(?:out of|/|stars?)?', rating_text)
                if rating_match:
                    detail['Rating_Score'] = rating_match.group(1)
                # Extract review count
                review_match = re.search(r'\((\d+)\)|(\d+)\s*(?:reviews?|ratings?)', rating_text, re.IGNORECASE)
                if review_match:
                    detail['Review_Count'] = review_match.group(1) or review_match.group(2)
            
            # Alternative rating extraction from page text
            if not detail['Rating_Score']:
                rating_match = re.search(r'(\d+\.?\d*)\s*(?:Stars?|out of 5)', page_text, re.IGNORECASE)
                if rating_match:
                    detail['Rating_Score'] = rating_match.group(1)
                    
            if not detail['Review_Count']:
                review_match = re.search(r'(\d+)\s*(?:Reviews?|Ratings?)', page_text, re.IGNORECASE)
                if review_match:
                    detail['Review_Count'] = review_match.group(1)
                    
            # Get Original and Discount prices from detail page (more accurate)
            price_container = await detail_page.query_selector('[data-testid="product-price"], .product-price, .css-1emn094')
            if price_container:
                price_text = await price_container.inner_text()
                prices = re.findall(r'₱[\d,]+(?:\.\d+)?', price_text)
                if prices:
                    detail['prices_from_detail'] = prices
                    
            await detail_page.close()
            
        except Exception as e:
            print(f"Error scraping product detail ({product_url}): {e}")
            
        return detail
    
    async def scrape_all_products(self):
        """Main scraping function"""
        print(f"\n{'='*60}")
        print(f"Starting Nike Philippines Scraper")
        print(f"URL: {BASE_URL}")
        print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'='*60}\n")
        
        await self.setup_browser()
        
        try:
            # Step 1: Open website
            print("Step 1: Opening Nike Philippines website...")
            await self.page.goto(BASE_URL, timeout=60000, wait_until='domcontentloaded')
            await asyncio.sleep(3)
            
            # Handle cookie consent if present
            try:
                cookie_btn = await self.page.query_selector('button[data-testid="dialog-accept-button"], .cookie-accept, #acceptCookies')
                if cookie_btn:
                    await cookie_btn.click()
                    await asyncio.sleep(1)
            except Exception:
                pass
            
            # Step 2: Load all products by scrolling
            print("\nStep 2: Loading all products...")
            await self.scroll_to_load_all()
            
            # Get all product cards
            product_cards = await self.get_product_cards()
            print(f"\nFound {len(product_cards)} total product cards on listing page")
            
            # Extract basic info from each card
            print("\nExtracting product information...")
            all_products_basic = []
            
            for i, card in enumerate(product_cards):
                try:
                    product_info = await self.extract_product_list_info(card)
                    if product_info.get('Product_URL') and product_info['Product_URL'] not in self.seen_urls:
                        self.seen_urls.add(product_info['Product_URL'])
                        all_products_basic.append(product_info)
                        print(f"  [{i+1}/{len(product_cards)}] Extracted: {product_info.get('Product_Name', 'Unknown')[:50]}...")
                except Exception as e:
                    print(f"  [{i+1}] Error extracting card: {e}")
                    
            print(f"\nExtracted {len(all_products_basic)} unique products from listing")
            
            # Step 3: Scrape detailed info for each product
            print("\nScraping detailed product information...")
            
            for i, product in enumerate(all_products_basic):
                if not product.get('Product_URL'):
                    continue
                    
                print(f"  [{i+1}/{len(all_products_basic)}] Scraping details: {product.get('Product_Name', 'Unknown')[:40]}...")
                
                detail_info = await self.scrape_product_detail(product['Product_URL'])
                
                # Merge detail info with basic info
                product.update({
                    'Sizes_Available': detail_info.get('Sizes_Available', ''),
                    'Vouchers': detail_info.get('Vouchers', ''),
                    'Color_Shown': detail_info.get('Color_Shown', ''),
                    'Style_Code': detail_info.get('Style_Code', ''),
                    'Rating_Score': detail_info.get('Rating_Score', ''),
                    'Review_Count': detail_info.get('Review_Count', '')
                })
                
                # Update tagging if found in detail page
                if detail_info.get('Product_Tagging_Detail') and not product.get('Product_Tagging'):
                    product['Product_Tagging'] = detail_info['Product_Tagging_Detail']
                    
                # Update prices if found in detail page
                if detail_info.get('prices_from_detail'):
                    prices = detail_info['prices_from_detail']
                    if len(prices) >= 2:
                        product['Discount_Price'] = prices[0]
                        product['Original_Price'] = prices[1]
                    elif len(prices) == 1 and not product.get('Original_Price'):
                        product['Original_Price'] = prices[0]
                
                self.products.append(product)
                
                # Add delay between requests
                random_delay()
                
        except Exception as e:
            print(f"Error during scraping: {e}")
            
        finally:
            await self.close_browser()
            
        return self.products
    
    def filter_valid_products(self):
        """Filter products based on tagging and discount rules"""
        valid_products = []
        
        for product in self.products:
            tagging = product.get('Product_Tagging', '').strip()
            discount_price = product.get('Discount_Price', '').strip()
            
            # Check tagging
            if not tagging:
                self.empty_tagging_count += 1
                continue
                
            # Check discount price
            if not discount_price:
                self.empty_discount_count += 1
                continue
                
            valid_products.append(product)
            
        return valid_products
    
    def save_to_csv(self, products, filepath):
        """Save products to CSV file"""
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        
        with open(filepath, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=CSV_HEADERS, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(products)
            
        print(f"Saved {len(products)} products to {filepath}")
        
    def print_top_10_expensive(self, products):
        """Print top 10 most expensive products by discount price"""
        print(f"\n{'='*60}")
        print("TOP 10 MOST EXPENSIVE PRODUCTS (by Discount Price)")
        print(f"{'='*60}\n")
        
        # Create list with parsed prices
        products_with_prices = []
        for p in products:
            price = clean_price(p.get('Discount_Price', ''))
            if price:
                products_with_prices.append({
                    'Product_Name': p.get('Product_Name', 'Unknown'),
                    'Final_Price': price,
                    'Product_URL': p.get('Product_URL', '')
                })
                
        # Sort by price descending
        sorted_products = sorted(products_with_prices, key=lambda x: x['Final_Price'], reverse=True)
        
        # Print top 10
        for i, product in enumerate(sorted_products[:10], 1):
            print(f"{i}. {product['Product_Name']}")
            print(f"   Final Price: ₱{product['Final_Price']:,.2f}")
            print(f"   URL: {product['Product_URL']}")
            print()
            
    def create_top_20_rating_review(self, products):
        """Create ranking based on rating and review count"""
        print(f"\n{'='*60}")
        print("CREATING TOP 20 RANKING (Rating & Review Count)")
        print(f"{'='*60}\n")
        
        # Filter products with Review Count > 150
        eligible_products = []
        for p in products:
            review_count = extract_review_count(p.get('Review_Count', ''))
            rating = extract_rating(p.get('Rating_Score', ''))
            
            if review_count > 150:
                eligible_products.append({
                    **p,
                    'parsed_rating': rating,
                    'parsed_review_count': review_count
                })
                
        print(f"Products with Review Count > 150: {len(eligible_products)}")
        
        # Sort by Rating (desc), then by Review Count (desc)
        sorted_products = sorted(
            eligible_products,
            key=lambda x: (x['parsed_rating'], x['parsed_review_count']),
            reverse=True
        )
        
        # Assign ranks (same rank for same rating and review count)
        ranked_products = []
        current_rank = 1
        
        for i, product in enumerate(sorted_products[:20]):
            if i > 0:
                prev = sorted_products[i-1]
                # If different rating or review count, increment rank
                if (product['parsed_rating'] != prev['parsed_rating'] or 
                    product['parsed_review_count'] != prev['parsed_review_count']):
                    current_rank = i + 1
                    
            product['Rank'] = current_rank
            ranked_products.append(product)
            
        # Save to CSV
        top_20_headers = ['Rank'] + CSV_HEADERS
        
        with open(TOP_20_CSV, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=top_20_headers, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(ranked_products)
            
        print(f"Saved top 20 ranked products to {TOP_20_CSV}")
        
        return ranked_products


async def main():
    """Main execution function"""
    scraper = NikeScraper()
    
    # Scrape all products
    products = await scraper.scrape_all_products()
    
    print(f"\n{'='*60}")
    print("SCRAPING RESULTS")
    print(f"{'='*60}")
    print(f"Total products scraped: {len(products)}")
    
    # Step 3: Filter valid products and report empty tagging
    valid_products = scraper.filter_valid_products()
    
    print(f"\n*** Total products with empty tagging: {scraper.empty_tagging_count} ***")
    print(f"*** Total products with empty discount price: {scraper.empty_discount_count} ***")
    print(f"*** Valid products (with tagging and discount): {len(valid_products)} ***")
    
    # Step 4: Save valid products to CSV
    if valid_products:
        scraper.save_to_csv(valid_products, MAIN_CSV)
    else:
        print("\nNo valid products to save.")
        # If no products have both tagging and discount, save all with tagging for analysis
        products_with_tagging = [p for p in products if p.get('Product_Tagging', '').strip()]
        if products_with_tagging:
            print(f"Saving {len(products_with_tagging)} products with tagging (ignoring discount rule)...")
            scraper.save_to_csv(products_with_tagging, MAIN_CSV)
            valid_products = products_with_tagging
    
    # Step 5A: Print Top 10 Most Expensive Products
    if valid_products:
        scraper.print_top_10_expensive(valid_products)
    
    # Step 5B: Create Top 20 Rating/Review ranking
    if valid_products:
        scraper.create_top_20_rating_review(valid_products)
    
    print(f"\n{'='*60}")
    print("SCRAPING COMPLETED")
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Output files saved to: {OUTPUT_DIR}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    asyncio.run(main())
