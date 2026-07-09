CS50 playlist
#!/usr/bin/env python3
"""
Simple test for Personal-2 Edge browser automation
"""

import asyncio
import sys
import os

# Add the project root to Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from skills.productivity.browser_interact import (
    browser_search_google, browser_search_youtube, browser_play_youtube_video
)
from livekit.agents import RunContext

# Create a mock RunContext for testing
class MockRunContext:
    pass

async def test_edge_browser():
    """Test Edge browser automation"""
    print("🚀 Testing Personal-2 Edge Browser Automation...")
    print("=" * 60)
    
    try:
        context = MockRunContext()
        
        # Test 1: Google Search
        print("📚 Step 1: Testing Google search for 'CS50'...")
        result1 = await browser_search_google(context, "CS50")
        print(f"Result: {result1}")
        await asyncio.sleep(3)
        
        # Test 2: YouTube Search
        print("\n🎥 Step 2: Testing YouTube search for 'CS50 playlist'...")
        result2 = await browser_search_youtube(context, "CS50 playlist")
        print(f"Result: {result2}")
        await asyncio.sleep(3)
        
        # Test 3: Play Video
        print("\n▶️ Step 3: Testing video play...")
        result3 = await browser_play_youtube_video(context)
        print(f"Result: {result3}")
        await asyncio.sleep(2)
        
        print("\n" + "=" * 60)
        print("🎉 Edge browser automation test completed!")
        print("Check your Personal-2 Edge browser to see the results!")
        
    except Exception as e:
        print(f"❌ Error during test: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(test_edge_browser())
