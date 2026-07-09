#!/usr/bin/env python3
"""
Test Brave browser automation without LiveKit dependencies
"""

import asyncio
import sys
import os

# Add the project root to Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

async def test_brave_detection():
    """Test Brave browser detection"""
    print("🚀 Testing Brave Browser Detection...")
    print("=" * 50)
    
    try:
        # Test imports
        print("📦 Testing imports...")
        
        try:
            from selenium import webdriver
            from selenium.webdriver.chrome.service import Service
            from webdriver_manager.chrome import ChromeDriverManager
            print("✅ Selenium imports successful")
        except ImportError as e:
            print(f"❌ Selenium import failed: {e}")
            return
        
        try:
            import pyautogui
            print("✅ PyAutoGUI import successful")
        except ImportError as e:
            print(f"❌ PyAutoGUI import failed: {e}")
        
        try:
            import pygetwindow as gw
            print("✅ PyGetWindow import successful")
        except ImportError as e:
            print(f"❌ PyGetWindow import failed: {e}")
        
        # Test Brave detection
        print("\n🔍 Testing Brave browser detection...")
        
        # Check if Brave is installed
        brave_paths = [
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
        ]
        
        brave_found = False
        for path in brave_paths:
            if os.path.exists(path):
                print(f"✅ Found Brave at: {path}")
                brave_found = True
                break
        
        if not brave_found:
            print("❌ Brave browser not found in standard locations")
            print("💡 Make sure Brave is installed")
        
        # Test Chrome driver
        print("\n🔧 Testing Chrome driver...")
        try:
            driver_path = ChromeDriverManager().install()
            print(f"✅ Chrome driver found at: {driver_path}")
        except Exception as e:
            print(f"❌ Chrome driver failed: {e}")
        
        # Test browser window detection
        print("\n🪟 Testing browser window detection...")
        try:
            windows = gw.getAllWindows()
            browser_windows = []
            for window in windows:
                title_lower = window.title.lower()
                if any(browser in title_lower for browser in ['brave', 'chrome', 'edge']):
                    browser_windows.append(window.title)
            
            if browser_windows:
                print(f"✅ Found browser windows: {browser_windows}")
            else:
                print("ℹ️ No browser windows currently open")
        except Exception as e:
            print(f"❌ Window detection failed: {e}")
        
        print("\n" + "=" * 50)
        print("🎉 Browser detection test completed!")
        
    except Exception as e:
        print(f"❌ Test failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(test_brave_detection())
