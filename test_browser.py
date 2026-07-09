#!/usr/bin/env python3
"""
Test script for browser automation
Run this to test if Brave/Edge browser automation is working correctly
"""

import asyncio
import sys
import os

# Add the project root to Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from skills.productivity.browser_interact import BrowserController

async def test_browser_automation():
    """Test the browser automation functionality"""
    print("🚀 Testing Browser Automation...")
    print("=" * 50)
    
    # Initialize browser controller
    controller = BrowserController()
    
    print(f"📊 Browser Type Detected: {controller.browser_type}")
    
    if not controller.browser_type:
        print("❌ No supported browser found!")
        print("Make sure Brave or Edge is installed.")
        return
    
    print(f"✅ Browser {controller.browser_type} is ready!")
    
    # Test driver initialization
    driver = controller._get_driver()
    if driver:
        print("✅ Browser driver initialized successfully!")
        
        try:
            # Test basic navigation
            print("🌐 Testing navigation to Google...")
            driver.get("https://www.google.com")
            print(f"✅ Successfully navigated to: {driver.current_url}")
            
            # Test page title
            title = driver.title
            print(f"📄 Page title: {title}")
            
            # Test search functionality
            print("🔍 Testing search functionality...")
            from selenium.webdriver.common.by import By
            from selenium.webdriver.common.keys import Keys
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            
            search_box = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.NAME, "q"))
            )
            search_box.clear()
            search_box.send_keys("Friday AI Assistant")
            search_box.send_keys(Keys.RETURN)
            
            print("✅ Search completed successfully!")
            print(f"📄 Search results page title: {driver.title}")
            
        except Exception as e:
            print(f"❌ Error during testing: {e}")
        finally:
            # Close the browser
            print("🔄 Closing browser...")
            controller.close_driver()
            print("✅ Browser closed successfully!")
    else:
        print("❌ Failed to initialize browser driver!")
    
    print("=" * 50)
    print("🎉 Browser automation test completed!")

if __name__ == "__main__":
    asyncio.run(test_browser_automation())
