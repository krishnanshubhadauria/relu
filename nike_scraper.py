"""
Nike Philippines Product Scraper
Scrapes ALL product details from https://www.nike.com/ph/w using Playwright
Handles pagination to load 3000+ products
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
# Using seasonal sale page which has 3000+ products
BASE_URL = "https://www.nike.com/ph/w/seasonal-sale-lt4x"
OUTPUT_DIR = "/app/output"
MAIN_CSV = os.path.join(OUTPUT_DIR, "nike_products.csv")
TOP_20_CSV = os.path.join(OUTPUT_DIR, "top_20_rating_review.csv")
DELAY_MIN = 0.5  # Minimum delay between requests (seconds)
DELAY_MAX = 1.5  # Maximum delay between requests (seconds)
MAX_SCROLL_ITERATIONS = 500  # Safety limit for scrolling

# CSV Headers - Updated order to match requirement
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


def random_delay():
    """Add random delay to avoid rate limiting"""
    delay = random.uniform(DELAY_MIN, DELAY_MAX)
    time.sleep(delay)


def clean_price(price_str):
    """Extract numeric price from string like '₱5,999' -> 5999"""
    if not price_str:
        return None
    # Remove currency symbols and commas, extract numbers
    numbers = re.findall(r'[\d,]+(?:\.\d+)?', str(price_str).replace(',', ''))
    if numbers:
        try:
            return float(numbers[0].replace(',', ''))
        except ValueError:
            return None
    return None


def extract_numeric_price(price_str):
    """Extract just the numeric value from price string"""
    if not price_str:
        return ""
    # Find all numbers in the price string
    numbers = re.findall(r'[\d,]+', str(price_str))
    if numbers:
        return numbers[0].replace(',', '')
    return ""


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
        numbers = re.findall(r'\d+\.?\d*', str(rating_str))
        if numbers:
            return float(numbers[0])
    except ValueError:
        pass
    return 0.0


def normalize_tagging(tag):
    """Normalize product tagging to uppercase format"""
    if not tag:
        return ""
    tag = tag.strip()
    # Map common tags to standardized format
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
        """Initialize Playwright browser"""
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=True,
            args=['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage']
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
        """Scroll down the page to load ALL products (infinite scroll/pagination)"""
        print("Scrolling to load ALL products (this may take several minutes for 3000+ products)...")
        
        previous_product_count = 0
        scroll_iterations = 0
        no_change_count = 0
        
        # First, get the total product count displayed
        try:
            count_el = await self.page.query_selector('[data-testid="product-count"], .product-count, .wall-header__item_count')
            if count_el:
                count_text = await count_el.inner_text()
                total_match = re.search(r'(\d+)', count_text)
                if total_match:
                    expected_total = int(total_match.group(1))
                    print(f"  Expected total products: {expected_total}")
        except Exception as e:
            print(f"  Could not get total count: {e}")
        
        while scroll_iterations < MAX_SCROLL_ITERATIONS:
            # Scroll to bottom using different techniques
            await self.page.evaluate("""
                // Scroll to the very bottom
                window.scrollTo(0, document.body.scrollHeight);
            """)
            await asyncio.sleep(1)
            
            # Also scroll the product grid container if it exists
            await self.page.evaluate("""
                const productContainer = document.querySelector('.product-grid, [data-testid="product-grid"]');
                if (productContainer) {
                    productContainer.scrollTop = productContainer.scrollHeight;
                }
            """)
            await asyncio.sleep(1)
            
            # Try clicking "Load More" button if present - various selectors
            load_more_selectors = [
                'button[data-testid="product-wall-load-more-btn"]',
                'button[data-testid="load-more-btn"]',
                'button.css-y4yq0g',
                'button:has-text("Load More")',
                '.load-more-button',
                '[data-component="load-more"]',
                'a[aria-label="Next"]',
                '.pagination-next',
                'button.css-n2cq2a'
            ]
            
            clicked = False
            for selector in load_more_selectors:
                try:
                    load_more = await self.page.query_selector(selector)
                    if load_more:
                        is_visible = await load_more.is_visible()
                        is_enabled = await load_more.is_enabled()
                        if is_visible and is_enabled:
                            await load_more.scroll_into_view_if_needed()
                            await asyncio.sleep(0.3)
                            await load_more.click()
                            print(f"  Clicked load more button: {selector}")
                            await asyncio.sleep(2)
                            clicked = True
                            no_change_count = 0
                            break
                except Exception:
                    pass
            
            # Count current products
            current_products = await self.page.query_selector_all('.product-card, [data-testid="product-card"]')
            current_count = len(current_products)
            
            # Print progress every 100 products or when changed
            if current_count != previous_product_count or scroll_iterations % 10 == 0:
                print(f"  Products loaded: {current_count} (iteration {scroll_iterations})")
            
            if current_count == previous_product_count:
                no_change_count += 1
                if no_change_count >= 15:  # No new products after 15 attempts
                    print(f"  No more products to load after {scroll_iterations} scroll iterations")
                    break
            else:
                no_change_count = 0
                
            previous_product_count = current_count
            scroll_iterations += 1
            
        print(f"Finished loading - Total products visible: {previous_product_count}")
        return previous_product_count
        
    async def get_product_cards(self):
        """Get all product card elements from the page"""
        # Wait for product grid to load
        try:
            await self.page.wait_for_selector('.product-card, [data-testid="product-card"], .product-grid__items', timeout=30000)
        except PlaywrightTimeout:
            print("Warning: Timeout waiting for product cards")
        
        # Common selectors for Nike product cards
        selectors = [
            '.product-card',
            '[data-testid="product-card"]',
            '.product-grid__card',
            'div[data-qa="product-card"]',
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
                    product['Product_Url'] = href
            
            # Product Image URL
            img = await card.query_selector('img')
            if img:
                src = await img.get_attribute('src')
                if not src:
                    src = await img.get_attribute('data-src')
                product['Product_Image_Url'] = src or ''
            
            # Product Tagging (e.g., "Sustainable Materials", "Best Seller")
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
                    raw_tag = (await tag_el.inner_text()).strip()
                    product['Product_Tagging'] = normalize_tagging(raw_tag)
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
                    
            # Product Description/Subtitle (from listing)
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
                        product['Discount_Price'] = extract_numeric_price(prices[0])
                        product['Original_Price'] = extract_numeric_price(prices[1])
                    elif len(prices) == 1:
                        product['Original_Price'] = extract_numeric_price(prices[0])
                    
                    # Extract voucher/discount percentage
                    voucher_match = re.search(r'(\d+%\s*off)', price_text, re.IGNORECASE)
                    if voucher_match:
                        product['Vouchers'] = voucher_match.group(1)
                    break
                    
            # Color count
            color_selectors = [
                '.product-card__product-count',
                '[data-testid="product-card__product-count"]'
            ]
            for sel in color_selectors:
                color_el = await card.query_selector(sel)
                if color_el:
                    color_text = (await color_el.inner_text()).strip()
                    # Extract number from "4 Colours"
                    color_match = re.search(r'(\d+)', color_text)
                    if color_match:
                        product['Available_Colors'] = color_match.group(1)
                    break
                    
        except Exception as e:
            print(f"Error extracting product list info: {e}")
            
        return product
    
    async def scrape_product_detail(self, product_url):
        """Scrape detailed product information from individual product page"""
        detail = {
            'Size_Available': '',
            'Vouchers': '',
            'Color_Shown': '',
            'Style_Code': '',
            'Rating_Score': '',
            'Review_Count': '',
            'Product_Description': '',
            'Available_Colors': ''
        }
        
        detail_page = None
        try:
            # Open new page for product detail
            detail_page = await self.context.new_page()
            await detail_page.goto(product_url, timeout=60000, wait_until='domcontentloaded')
            await asyncio.sleep(2)
            
            # Wait for product content
            try:
                await detail_page.wait_for_selector('h1, [data-testid="product-title"], #pdp_product_title', timeout=15000)
            except PlaywrightTimeout:
                pass
            
            # Get Product Tagging from detail page
            tagging_detail_selectors = [
                '.product-tag',
                '[data-testid="product-tag"]',
                '.headline-5.pb3-sm',
                '.ncss-base.pb3-sm',
                'p.css-1y6fyyc'
            ]
            for sel in tagging_detail_selectors:
                tag_el = await detail_page.query_selector(sel)
                if tag_el:
                    tag_text = (await tag_el.inner_text()).strip()
                    if tag_text:
                        detail['Product_Tagging_Detail'] = normalize_tagging(tag_text)
                    break
            
            # Get full page text for parsing various fields
            page_text = await detail_page.evaluate('() => document.body.innerText')
            
            # Full Product Description
            desc_selectors = [
                '[data-testid="product-description"]',
                '.description-preview',
                '.product-description',
                '.css-1pbvugb'
            ]
            for sel in desc_selectors:
                desc_el = await detail_page.query_selector(sel)
                if desc_el:
                    desc_text = (await desc_el.inner_text()).strip()
                    if desc_text and len(desc_text) > 20:
                        detail['Product_Description'] = desc_text
                        break
            
            # Sizes Available
            sizes = []
            # Method 1: Get from size selector grid
            size_elements = await detail_page.query_selector_all('input[name="skuAndSize"]:not([disabled]), [data-testid="size-selector"] input:not([disabled])')
            if size_elements:
                for input_el in size_elements:
                    input_id = await input_el.get_attribute('id')
                    if input_id:
                        label = await detail_page.query_selector(f'label[for="{input_id}"]')
                        if label:
                            size_text = await label.inner_text()
                            if size_text:
                                sizes.append(size_text.strip())
            
            # Method 2: Try button-based size selectors
            if not sizes:
                size_buttons = await detail_page.query_selector_all('[data-testid="available-size"], button[aria-label*="Size"]:not([disabled])')
                for btn in size_buttons:
                    text = await btn.inner_text()
                    if text and not 'out of stock' in text.lower():
                        sizes.append(text.strip())
                        
            detail['Size_Available'] = ','.join(sizes) if sizes else ''
            
            # Available Colors count
            color_swatches = await detail_page.query_selector_all('[data-testid="colorway-selector"] img, .colorway-selector img, [aria-label*="color"] img')
            if color_swatches:
                detail['Available_Colors'] = str(len(color_swatches))
            
            # Vouchers/Promotions
            voucher_match = re.search(r'(\d+%\s*off)', page_text, re.IGNORECASE)
            if voucher_match:
                detail['Vouchers'] = voucher_match.group(1)
            
            # Color Shown
            color_match = re.search(r'Colou?r\s*Shown[:\s]*([^\n]+)', page_text, re.IGNORECASE)
            if color_match:
                detail['Color_Shown'] = color_match.group(1).strip()
            
            # Style Code
            style_match = re.search(r'Style[:\s]*([A-Z]{2,3}[\d]{3,5}[-\s]?[\d]{3})', page_text, re.IGNORECASE)
            if style_match:
                detail['Style_Code'] = style_match.group(1).strip().replace(' ', '')
            else:
                # Extract from URL
                url_style_match = re.search(r'/([A-Z]{2,3}\d{3,5}-\d{3})$', product_url, re.IGNORECASE)
                if url_style_match:
                    detail['Style_Code'] = url_style_match.group(1).upper()
            
            # Rating Score and Review Count - look for reviews section
            # Try to find "Reviews (XX)" pattern and "X.X stars"
            review_match = re.search(r'Reviews?\s*\((\d+)\)', page_text, re.IGNORECASE)
            if review_match:
                detail['Review_Count'] = review_match.group(1)
            else:
                review_match2 = re.search(r'(\d+)\s*Reviews?', page_text, re.IGNORECASE)
                if review_match2:
                    detail['Review_Count'] = review_match2.group(1)
            
            rating_match = re.search(r'(\d+\.?\d*)\s*(?:Stars?|out of 5|star)', page_text, re.IGNORECASE)
            if rating_match:
                detail['Rating_Score'] = rating_match.group(1)
            
            # Get prices from detail page
            price_container = await detail_page.query_selector('[data-testid="product-price"], .product-price, .css-1emn094')
            if price_container:
                price_text = await price_container.inner_text()
                prices = re.findall(r'₱[\d,]+(?:\.\d+)?', price_text)
                if prices:
                    detail['prices_from_detail'] = [extract_numeric_price(p) for p in prices]
                    
                # Extract voucher from price area
                if not detail['Vouchers']:
                    voucher_match = re.search(r'(\d+%\s*off)', price_text, re.IGNORECASE)
                    if voucher_match:
                        detail['Vouchers'] = voucher_match.group(1)
                    
        except Exception as e:
            print(f"Error scraping product detail ({product_url}): {e}")
        finally:
            if detail_page:
                try:
                    await detail_page.close()
                except:
                    pass
            
        return detail
    
    async def scrape_all_products(self):
        """Main scraping function"""
        print(f"\n{'='*60}")
        print(f"Starting Nike Philippines Scraper")
        print(f"URL: {BASE_URL}")
        print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"Target: ALL products (3000+)")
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
                
            # Handle location popup (dismiss to stay on Philippines site)
            try:
                # Look for Philippines button or close button
                ph_btn = await self.page.query_selector('button:has-text("Philippines"), [aria-label="Close"]')
                if ph_btn:
                    await ph_btn.click()
                    await asyncio.sleep(1)
                # Try clicking the X/close button
                close_btn = await self.page.query_selector('[data-testid="dialog-close"], .modal-close, button[aria-label="Close"]')
                if close_btn:
                    await close_btn.click()
                    await asyncio.sleep(0.5)
            except Exception:
                pass
            
            # Step 2: Load ALL products by scrolling
            print("\nStep 2: Loading ALL products (handling pagination)...")
            total_products = await self.scroll_to_load_all()
            
            # Get all product cards
            product_cards = await self.get_product_cards()
            print(f"\nTotal product cards on listing page: {len(product_cards)}")
            
            # Extract basic info from each card
            print("\nStep 3: Extracting product information from listing...")
            all_products_basic = []
            
            for i, card in enumerate(product_cards):
                try:
                    product_info = await self.extract_product_list_info(card)
                    if product_info.get('Product_Url') and product_info['Product_Url'] not in self.seen_urls:
                        self.seen_urls.add(product_info['Product_Url'])
                        all_products_basic.append(product_info)
                        if (i + 1) % 100 == 0:
                            print(f"  [{i+1}/{len(product_cards)}] Processed...")
                except Exception as e:
                    print(f"  [{i+1}] Error extracting card: {e}")
                    
            print(f"\nExtracted {len(all_products_basic)} unique products from listing")
            
            # Step 4: Scrape detailed info for each product
            print("\nStep 4: Scraping detailed product information (this may take a while)...")
            
            for i, product in enumerate(all_products_basic):
                if not product.get('Product_Url'):
                    continue
                
                if (i + 1) % 50 == 0:
                    print(f"  [{i+1}/{len(all_products_basic)}] Scraping details...")
                
                detail_info = await self.scrape_product_detail(product['Product_Url'])
                
                # Merge detail info with basic info
                if detail_info.get('Size_Available'):
                    product['Size_Available'] = detail_info['Size_Available']
                else:
                    product['Size_Available'] = product.get('Size_Available', '')
                    
                if detail_info.get('Vouchers') and not product.get('Vouchers'):
                    product['Vouchers'] = detail_info['Vouchers']
                    
                if detail_info.get('Color_Shown'):
                    product['Color_Shown'] = detail_info['Color_Shown']
                    
                if detail_info.get('Style_Code'):
                    product['Style_Code'] = detail_info['Style_Code']
                    
                if detail_info.get('Rating_Score'):
                    product['Rating_Score'] = detail_info['Rating_Score']
                    
                if detail_info.get('Review_Count'):
                    product['Review_Count'] = detail_info['Review_Count']
                    
                if detail_info.get('Product_Description') and len(detail_info['Product_Description']) > len(product.get('Product_Description', '')):
                    product['Product_Description'] = detail_info['Product_Description']
                    
                if detail_info.get('Available_Colors') and not product.get('Available_Colors'):
                    product['Available_Colors'] = detail_info['Available_Colors']
                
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
            import traceback
            traceback.print_exc()
            
        finally:
            await self.close_browser()
            
        return self.products
    
    def filter_valid_products(self):
        """Filter products based on tagging and discount rules"""
        valid_products = []
        
        for product in self.products:
            tagging = product.get('Product_Tagging', '').strip()
            discount_price = product.get('Discount_Price', '')
            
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
        """Save products to CSV file with exact header format"""
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        
        with open(filepath, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=CSV_HEADERS, extrasaction='ignore')
            writer.writeheader()
            for product in products:
                # Ensure all fields exist
                row = {header: product.get(header, '') for header in CSV_HEADERS}
                writer.writerow(row)
            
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
                    'Product_Url': p.get('Product_Url', '')
                })
                
        # Sort by price descending
        sorted_products = sorted(products_with_prices, key=lambda x: x['Final_Price'], reverse=True)
        
        # Print top 10
        for i, product in enumerate(sorted_products[:10], 1):
            print(f"{i}. {product['Product_Name']}")
            print(f"   Final Price: ₱{product['Final_Price']:,.0f}")
            print(f"   URL: {product['Product_Url']}")
            print()
            
    def create_top_20_rating_review(self, products):
        """Create ranking based on rating and review count (Review Count > 150)"""
        print(f"\n{'='*60}")
        print("CREATING TOP 20 RANKING (Rating & Review Count)")
        print("Eligibility: Review Count > 150")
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
        
        if not eligible_products:
            print("No products meet the eligibility criteria (Review Count > 150)")
            # Save empty CSV with headers
            with open(TOP_20_CSV, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=['Rank'] + CSV_HEADERS, extrasaction='ignore')
                writer.writeheader()
            print(f"Saved empty ranking file to {TOP_20_CSV}")
            return []
        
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
            for product in ranked_products:
                row = {'Rank': product['Rank']}
                row.update({header: product.get(header, '') for header in CSV_HEADERS})
                writer.writerow(row)
            
        print(f"Saved top {len(ranked_products)} ranked products to {TOP_20_CSV}")
        
        # Print top 5 for verification
        print("\nTop 5 Products by Rating/Review:")
        for p in ranked_products[:5]:
            print(f"  Rank {p['Rank']}: {p.get('Product_Name', 'Unknown')} - Rating: {p['parsed_rating']}, Reviews: {p['parsed_review_count']}")
        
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
        print("\nNo valid products to save (with both tagging and discount price).")
        # Save all products with tagging for analysis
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
    print(f"  - {MAIN_CSV}")
    print(f"  - {TOP_20_CSV}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    asyncio.run(main())
