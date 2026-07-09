#!/usr/bin/env python3
"""
Simple test script for browser automation
"""

import asyncio
import sys
import os

# Add the project root to Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from skills.productivity.browser_interact import BrowserController

async def simple_test():
    """Simple test of browser controller"""
    print("🚀 Simple Browser Test...")
    print("=" * 40)
    
    try:
        # Initialize browser controller
        controller = BrowserController()
        print(f"✅ Browser controller initialized")
        print(f"📊 Browser type: {controller.browser_type}")
        
        # Test driver initialization
        driver = controller._get_driver()
        if driver:
            print("✅ Browser driver created successfully!")
            
            # Test navigation
            print("🌐 Testing navigation to Google...")
            driver.get("https://www.google.com")
            print(f"✅ Navigated to: {driver.current_url}")
            
            # Close browser
            controller.close_driver()
            print("✅ Browser closed successfully!")
        else:
            print("❌ Failed to create browser driver")
            
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(simple_test())
