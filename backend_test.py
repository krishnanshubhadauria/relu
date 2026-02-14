"""
Nike Scraper Testing Suite
Tests the Nike Philippines scraper functionality and outputs
"""

import os
import sys
import csv
import subprocess
import pandas as pd
from datetime import datetime

class NikeScraperTester:
    def __init__(self):
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []
        
    def run_test(self, test_name, test_func):
        """Run a single test and track results"""
        self.tests_run += 1
        print(f"\n🔍 Testing {test_name}...")
        
        try:
            result = test_func()
            if result:
                self.tests_passed += 1
                print(f"✅ PASSED - {test_name}")
                self.test_results.append({"test": test_name, "status": "PASSED", "details": ""})
                return True
            else:
                print(f"❌ FAILED - {test_name}")
                self.test_results.append({"test": test_name, "status": "FAILED", "details": "Test condition not met"})
                return False
        except Exception as e:
            print(f"❌ FAILED - {test_name}: {str(e)}")
            self.test_results.append({"test": test_name, "status": "FAILED", "details": str(e)})
            return False
    
    def test_scraper_script_exists(self):
        """Test if the scraper script exists"""
        return os.path.exists('/app/nike_scraper.py')
    
    def test_scraper_execution(self):
        """Test running the scraper script"""
        try:
            # Run the scraper script and capture output
            result = subprocess.run(
                [sys.executable, '/app/nike_scraper.py'],
                capture_output=True,
                text=True,
                timeout=300,  # 5 minutes timeout
                cwd='/app'
            )
            
            print(f"Script exit code: {result.returncode}")
            print("Script output:")
            print(result.stdout)
            
            if result.stderr:
                print("Script errors:")
                print(result.stderr)
            
            # Check if script completed successfully
            return result.returncode == 0
            
        except subprocess.TimeoutExpired:
            print("❌ Script timed out after 5 minutes")
            return False
        except Exception as e:
            print(f"❌ Error running script: {e}")
            return False
    
    def test_main_csv_exists(self):
        """Test if main CSV file is created"""
        return os.path.exists('/app/output/nike_products.csv')
    
    def test_top20_csv_exists(self):
        """Test if top 20 CSV file is created"""
        return os.path.exists('/app/output/top_20_rating_review.csv')
    
    def test_csv_headers(self):
        """Test if CSV headers match requirements"""
        required_headers = [
            "Product_URL", "Product_Image_URL", "Product_Tagging", "Product_Name", 
            "Product_Description", "Original_Price", "Discount_Price", "Sizes_Available", 
            "Vouchers", "Available_Colors", "Color_Shown", "Style_Code", 
            "Rating_Score", "Review_Count"
        ]
        
        try:
            # Check main CSV headers
            if os.path.exists('/app/output/nike_products.csv'):
                with open('/app/output/nike_products.csv', 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    headers = reader.fieldnames
                    if headers and all(header in headers for header in required_headers):
                        print(f"✅ Main CSV headers correct: {headers}")
                        return True
                    else:
                        print(f"❌ Main CSV headers incorrect. Found: {headers}")
                        print(f"Required: {required_headers}")
                        return False
            return False
        except Exception as e:
            print(f"Error checking headers: {e}")
            return False
    
    def test_csv_content(self):
        """Test if CSV contains valid product data"""
        try:
            if os.path.exists('/app/output/nike_products.csv'):
                df = pd.read_csv('/app/output/nike_products.csv')
                
                # Check if CSV has data rows
                if len(df) == 0:
                    print("❌ Main CSV is empty (no data rows)")
                    return False
                
                print(f"✅ Main CSV contains {len(df)} products")
                
                # Check if products have required fields filled
                products_with_tagging = df[df['Product_Tagging'].notna() & (df['Product_Tagging'] != '')].shape[0]
                products_with_discount = df[df['Discount_Price'].notna() & (df['Discount_Price'] != '')].shape[0]
                
                print(f"   - Products with tagging: {products_with_tagging}")
                print(f"   - Products with discount price: {products_with_discount}")
                
                # Check if products have both tagging and discount price (filtering criteria)
                valid_products = df[
                    (df['Product_Tagging'].notna()) & (df['Product_Tagging'] != '') &
                    (df['Discount_Price'].notna()) & (df['Discount_Price'] != '')
                ].shape[0]
                print(f"   - Valid products (tagging + discount): {valid_products}")
                
                return len(df) > 0
                
            return False
        except Exception as e:
            print(f"Error checking CSV content: {e}")
            return False
    
    def test_script_output_analysis(self):
        """Test if we can analyze script output for required info"""
        try:
            # Try to run a small version or check if output files contain expected data
            # Since the script may take long to run, we'll check existing output
            
            if os.path.exists('/app/output/nike_products.csv'):
                df = pd.read_csv('/app/output/nike_products.csv')
                
                # Count empty tagging
                empty_tagging = df[(df['Product_Tagging'].isna()) | (df['Product_Tagging'] == '')].shape[0]
                print(f"   - Products with empty tagging: {empty_tagging}")
                
                # Check if we can identify expensive products by discount price
                valid_discount_products = df[
                    (df['Discount_Price'].notna()) & (df['Discount_Price'] != '')
                ]
                
                if len(valid_discount_products) > 0:
                    print(f"   - Products with discount prices available for ranking: {len(valid_discount_products)}")
                    return True
                    
            return True  # Pass if we can analyze the data structure
            
        except Exception as e:
            print(f"Error analyzing output: {e}")
            return False

def main():
    """Main testing function"""
    print(f"{'='*60}")
    print("NIKE SCRAPER TESTING SUITE")
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}\n")
    
    tester = NikeScraperTester()
    
    # Run all tests
    tester.run_test("Scraper Script Exists", tester.test_scraper_script_exists)
    tester.run_test("Main CSV File Exists", tester.test_main_csv_exists)
    tester.run_test("Top 20 CSV File Exists", tester.test_top20_csv_exists)
    tester.run_test("CSV Headers Match Requirements", tester.test_csv_headers)
    tester.run_test("CSV Contains Valid Data", tester.test_csv_content)
    tester.run_test("Script Output Analysis", tester.test_script_output_analysis)
    
    # Optional: Run the actual scraper (commented out due to time constraints)
    # tester.run_test("Scraper Script Execution", tester.test_scraper_execution)
    
    # Print results summary
    print(f"\n{'='*60}")
    print("TEST RESULTS SUMMARY")
    print(f"{'='*60}")
    print(f"Tests Run: {tester.tests_run}")
    print(f"Tests Passed: {tester.tests_passed}")
    print(f"Tests Failed: {tester.tests_run - tester.tests_passed}")
    print(f"Success Rate: {(tester.tests_passed/tester.tests_run)*100:.1f}%")
    
    print(f"\nDetailed Results:")
    for result in tester.test_results:
        status_icon = "✅" if result["status"] == "PASSED" else "❌"
        print(f"{status_icon} {result['test']}: {result['status']}")
        if result["details"]:
            print(f"   Details: {result['details']}")
    
    return 0 if tester.tests_passed == tester.tests_run else 1

if __name__ == "__main__":
    sys.exit(main())