#!/usr/bin/env python3
"""
Test script for dynamic browser interaction
Tests the complete workflow: Open Brave -> Search Harvard CS50 -> Search YouTube -> Play playlist
"""

import asyncio
import sys
import os

# Add the project root to Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from skills.productivity.browser_interact import (
    browser_open_url, browser_search_google, browser_search_youtube, 
    browser_play_youtube_video, browser_open_youtube
)
from livekit.agents import RunContext

# Create a mock RunContext for testing
class MockRunContext:
    pass

async def test_dynamic_workflow():
    """Test the complete dynamic browser workflow"""
    print("🚀 Testing Dynamic Browser Workflow...")
    print("=" * 60)
    
    try:
        # Create mock context
        context = MockRunContext()
        
        # Step 1: Search for Harvard CS50 on Google
        print("📚 Step 1: Searching for Harvard CS50 on Google...")
        result1 = await browser_search_google(context, "Harvard CS50")
        print(f"Result: {result1}")
        await asyncio.sleep(3)
        
        # Step 2: Open YouTube
        print("\n🎥 Step 2: Opening YouTube...")
        result2 = await browser_open_youtube(context)
        print(f"Result: {result2}")
        await asyncio.sleep(3)
        
        # Step 3: Search for CS50 playlist on YouTube
        print("\n🔍 Step 3: Searching for CS50 playlist on YouTube...")
        result3 = await browser_search_youtube(context, "CS50 playlist")
        print(f"Result: {result3}")
        await asyncio.sleep(3)
        
        # Step 4: Play the first video
        print("\n▶️ Step 4: Playing first video...")
        result4 = await browser_play_youtube_video(context)
        print(f"Result: {result4}")
        await asyncio.sleep(2)
        
        print("\n" + "=" * 60)
        print("🎉 Dynamic browser workflow test completed!")
        print("Check your Brave browser to see the results!")
        
    except Exception as e:
        print(f"❌ Error during test: {e}")
        import traceback
        traceback.print_exc()

async def test_individual_functions():
    """Test individual browser functions"""
    print("\n🔧 Testing Individual Functions...")
    print("=" * 40)
    
    # Create mock context
    context = MockRunContext()
    
    # Test YouTube search
    print("Testing YouTube search...")
    result = await browser_search_youtube(context, "Python tutorial")
    print(f"YouTube search result: {result}")
    await asyncio.sleep(2)
    
    # Test YouTube open
    print("\nTesting YouTube open...")
    result = await browser_open_youtube(context)
    print(f"YouTube open result: {result}")
    await asyncio.sleep(2)

if __name__ == "__main__":
    print("Choose test mode:")
    print("1. Full dynamic workflow test")
    print("2. Individual functions test")
    print("3. Both")
    
    choice = input("Enter choice (1/2/3): ").strip()
    
    if choice == "1":
        asyncio.run(test_dynamic_workflow())
    elif choice == "2":
        asyncio.run(test_individual_functions())
    elif choice == "3":
        asyncio.run(test_dynamic_workflow())
        asyncio.run(test_individual_functions())
    else:
        print("Invalid choice. Running full workflow test...")
        asyncio.run(test_dynamic_workflow())
