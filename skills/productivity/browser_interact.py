import asyncio
import os
import time
import logging
from typing import Optional, Dict, Any, List

try:
    from livekit.agents import function_tool, RunContext
except ImportError:
    def function_tool(func):
        return func
    class RunContext:
        pass

# Optional dependencies
try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.edge.service import Service as EdgeService
    from selenium.webdriver.firefox.service import Service as FirefoxService
    from webdriver_manager.chrome import ChromeDriverManager
    from webdriver_manager.microsoft import EdgeChromiumDriverManager
    from webdriver_manager.firefox import GeckoDriverManager
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False

try:
    import pyautogui
    PYAUTOGUI_AVAILABLE = True
except ImportError:
    PYAUTOGUI_AVAILABLE = False

try:
    import pygetwindow as gw
    PYGETWINDOW_AVAILABLE = True
except ImportError:
    PYGETWINDOW_AVAILABLE = False

# Import existing open_app function
import sys
sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'system_control'))
from skills.system_control.open_app import open_app

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

class BrowserController:
    def __init__(self):
        self.driver = None
        self.browser_type = None
        self._detect_preferred_browser()
        
    def _detect_preferred_browser(self):
        """Use only Personal-2 Edge browser"""
        if not SELENIUM_AVAILABLE:
            self.browser_type = None
            return
            
        try:
            # Only use Edge
            EdgeChromiumDriverManager().install()
            self.browser_type = 'edge'
            log.info("Using Personal-2 Edge for browser automation")
            return
        except Exception as e:
            log.error(f"Failed to install Edge driver: {e}")
            
        log.warning("Personal-2 Edge not available for automation")
        self.browser_type = None
    
    def _find_brave_executable(self):
        """Find Brave browser executable path"""
        import os
        import platform
        
        system = platform.system()
        
        if system == "Windows":
            possible_paths = [
                r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
                r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
                os.path.expanduser(r"~\AppData\Local\BraveSoftware\Brave-Browser\Application\brave.exe"),
                r"C:\Users\{}\AppData\Local\BraveSoftware\Brave-Browser\Application\brave.exe".format(os.getenv('USERNAME', ''))
            ]
        elif system == "Darwin":  # macOS
            possible_paths = [
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                "/Applications/Brave.app/Contents/MacOS/Brave Browser"
            ]
        else:  # Linux
            possible_paths = [
                "/usr/bin/brave-browser",
                "/usr/bin/brave",
                "/snap/bin/brave",
                "/opt/brave.com/brave/brave"
            ]
        
        for path in possible_paths:
            if os.path.exists(path):
                return path
        
        return None
    
    def _find_edge_executable(self):
        """Find Edge browser executable path"""
        import os
        import platform
        
        system = platform.system()
        
        if system == "Windows":
            possible_paths = [
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                os.path.expanduser(r"~\AppData\Local\Microsoft\Edge\Application\msedge.exe"),
                r"C:\Users\{}\AppData\Local\Microsoft\Edge\Application\msedge.exe".format(os.getenv('USERNAME', ''))
            ]
        elif system == "Darwin":  # macOS
            possible_paths = [
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"
            ]
        else:  # Linux
            possible_paths = [
                "/usr/bin/microsoft-edge",
                "/usr/bin/microsoft-edge-stable",
                "/snap/bin/microsoft-edge"
            ]
        
        for path in possible_paths:
            if os.path.exists(path):
                return path
        
        return None
    
    def _get_driver(self):
        """Get or create a webdriver instance"""
        if not SELENIUM_AVAILABLE or not self.browser_type:
            return None
            
        if self.driver:
            return self.driver
            
        try:
            if self.browser_type == 'brave':
                service = Service(ChromeDriverManager().install())
                options = webdriver.ChromeOptions()
                
                # Brave browser specific configuration
                brave_path = self._find_brave_executable()
                if brave_path:
                    options.binary_location = brave_path
                    log.info(f"Found Brave at: {brave_path}")
                else:
                    log.warning("Brave executable not found, using default Chrome")
                
                options.add_argument('--no-sandbox')
                options.add_argument('--disable-dev-shm-usage')
                options.add_argument('--disable-blink-features=AutomationControlled')
                options.add_argument('--disable-web-security')
                options.add_argument('--allow-running-insecure-content')
                options.add_argument('--disable-extensions')
                options.add_argument('--disable-plugins')
                options.add_experimental_option("excludeSwitches", ["enable-automation"])
                options.add_experimental_option('useAutomationExtension', False)
                options.add_experimental_option("detach", True)
                
                self.driver = webdriver.Chrome(service=service, options=options)
                
            elif self.browser_type == 'edge':
                service = EdgeService(EdgeChromiumDriverManager().install())
                options = webdriver.EdgeOptions()
                
                # Edge specific configuration
                edge_path = self._find_edge_executable()
                if edge_path:
                    options.binary_location = edge_path
                    log.info(f"Found Edge at: {edge_path}")
                
                options.add_argument('--no-sandbox')
                options.add_argument('--disable-dev-shm-usage')
                options.add_argument('--disable-blink-features=AutomationControlled')
                options.add_argument('--disable-web-security')
                options.add_argument('--allow-running-insecure-content')
                options.add_argument('--disable-extensions')
                options.add_argument('--disable-plugins')
                options.add_experimental_option("excludeSwitches", ["enable-automation"])
                options.add_experimental_option('useAutomationExtension', False)
                options.add_experimental_option("detach", True)
                
                self.driver = webdriver.Edge(service=service, options=options)
            
            log.info(f"Browser driver initialized: {self.browser_type}")
            return self.driver
        except Exception as e:
            log.error(f"Failed to initialize browser driver: {e}")
            return None
    
    async def _ensure_browser_open(self, url: str = None) -> bool:
        """Ensure Personal-2 Edge browser is open and focused"""
        # Always use open_app to open Edge
        try:
            if url:
                # Open Edge with specific URL
                result = await open_app(None, url)
                log.info(f"Opened Edge with URL: {result}")
            else:
                # Open Edge browser
                result = await open_app(None, "edge")
                log.info(f"Opened Edge: {result}")
            
            if "opened" in result.lower() or "failed" not in result.lower():
                await asyncio.sleep(3)  # Wait for browser to load
                return True
            else:
                log.error(f"Failed to open Edge: {result}")
                return False
                    
        except Exception as e:
            log.error(f"Failed to open Edge: {e}")
            return False
    
    async def _navigate_with_keyboard(self, url: str):
        """Navigate to URL using keyboard shortcuts"""
        if not PYAUTOGUI_AVAILABLE:
            return
            
        try:
            # Focus address bar (Ctrl+L)
            pyautogui.hotkey('ctrl', 'l')
            await asyncio.sleep(0.5)
            
            # Type URL
            pyautogui.write(url)
            await asyncio.sleep(0.5)
            
            # Press Enter
            pyautogui.press('enter')
            await asyncio.sleep(1)
        except Exception as e:
            log.error(f"Keyboard navigation failed: {e}")
    
    async def _try_selenium_then_fallback(self, selenium_func, fallback_func, fallback_msg: str) -> str:
        """Try Selenium first, then fallback to keyboard shortcuts"""
        # Try Selenium first
        if self._get_driver():
            try:
                result = selenium_func()
                return f"✅ {result} (using Selenium automation)"
            except Exception as e:
                log.warning(f"Selenium automation failed: {e}")
        
        # Try keyboard fallback
        if PYAUTOGUI_AVAILABLE:
            result = fallback_func()
            return f"✅ {result} ({fallback_msg})"
        else:
            return "❌ Both Selenium and keyboard shortcuts unavailable"
    
    def close_driver(self):
        """Close the browser driver"""
        if self.driver:
            try:
                self.driver.quit()
                self.driver = None
                log.info("Browser driver closed")
            except Exception as e:
                log.error(f"Failed to close browser driver: {e}")

# Global controller instance
browser_controller = BrowserController()

@function_tool()
async def browser_open_url(context: RunContext, url: str) -> str:
    """
    Open a URL using Personal-2 Edge.
    """
    if not url.strip():
        return "❌ Please provide a URL to open"
    
    # Ensure URL has protocol
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url
    
    try:
        result = await open_app(None, url)
        log.info(f"Opened Edge with URL: {result}")
        await asyncio.sleep(3)
        return f"✅ Opened {url} (using Personal-2 Edge)"
    except Exception as e:
        return f"❌ Failed to open URL: {e}"

@function_tool()
async def browser_search_google(context: RunContext, query: str) -> str:
    """
    Perform a Google search using Personal-2 Edge.
    """
    if not query.strip():
        return "❌ Please provide a search query"
    
    try:
        # Open Edge with Google
        result = await open_app(None, "https://www.google.com")
        log.info(f"Opened Edge: {result}")
        await asyncio.sleep(3)
        
        if not PYAUTOGUI_AVAILABLE:
            return "❌ Keyboard automation not available"
        
        # Focus on search box and type
        pyautogui.click(400, 300)  # Click roughly in search box area
        await asyncio.sleep(1)
        pyautogui.typewrite(query)
        await asyncio.sleep(1)
        pyautogui.press('enter')
        await asyncio.sleep(2)
        
        return f"✅ Searched Google for: {query} (using Personal-2 Edge)"
    except Exception as e:
        return f"❌ Google search failed: {e}"

@function_tool()
async def browser_navigate(context: RunContext, action: str) -> str:
    """
    Navigate browser (back, forward, refresh).
    """
    action = action.lower().strip()
    valid_actions = ['back', 'forward', 'refresh', 'reload']
    
    if action not in valid_actions:
        return f"❌ Invalid action. Use one of: {', '.join(valid_actions)}"
    
    async def selenium_navigate():
        driver = browser_controller._get_driver()
        if driver:
            if action in ['back']:
                driver.back()
            elif action in ['forward']:
                driver.forward()
            elif action in ['refresh', 'reload']:
                driver.refresh()
            return f"Navigated {action}"
        return "Browser driver not available"
    
    def keyboard_navigate():
        if not PYAUTOGUI_AVAILABLE:
            return "❌ Keyboard navigation not available"
        
        if action in ['back']:
            pyautogui.hotkey('alt', 'left')
        elif action in ['forward']:
            pyautogui.hotkey('alt', 'right')
        elif action in ['refresh', 'reload']:
            pyautogui.press('f5')
        
        return f"Navigated {action}"
    
    return await browser_controller._try_selenium_then_fallback(
        selenium_navigate, keyboard_navigate, "using keyboard shortcuts"
    )

@function_tool()
async def browser_click_element(context: RunContext, description: str) -> str:
    """
    Click an element on the page by description (text, ID, class, etc.).
    """
    if not description.strip():
        return "❌ Please provide element description"
    
    def selenium_click():
        driver = browser_controller._get_driver()
        if not driver:
            return "Browser driver not available"
        
        # Try different selectors
        selectors = [
            (By.PARTIAL_LINK_TEXT, description),
            (By.LINK_TEXT, description),
            (By.ID, description),
            (By.CLASS_NAME, description),
            (By.XPATH, f"//*[contains(text(), '{description}')]"),
            (By.XPATH, f"//*[@title='{description}']"),
            (By.XPATH, f"//*[@alt='{description}']")
        ]
        
        for by, value in selectors:
            try:
                element = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((by, value))
                )
                element.click()
                return f"Clicked element: {description}"
            except Exception:
                continue
        
        return f"❌ Element not found: {description}"
    
    def keyboard_click():
        # Fallback: use Ctrl+F to search for text and try to click
        if not PYAUTOGUI_AVAILABLE:
            return "❌ Keyboard automation not available"
        
        # Open search (Ctrl+F)
        pyautogui.hotkey('ctrl', 'f')
        time.sleep(0.5)
        
        # Type description
        pyautogui.write(description)
        time.sleep(0.5)
        
        # Press Escape to close search and focus on found element
        pyautogui.press('escape')
        time.sleep(0.5)
        
        # Try to click at current mouse position or press Enter
        pyautogui.press('enter')
        
        return f"Attempted to click element: {description}"
    
    return await browser_controller._try_selenium_then_fallback(
        selenium_click, keyboard_click, "using search and keyboard"
    )

@function_tool()
async def browser_fill_form(context: RunContext, field_data: str) -> str:
    """
    Fill form fields. Format: "field1:value1,field2:value2"
    """
    if not field_data.strip():
        return "❌ Please provide field data in format 'field:value,field:value'"
    
    def selenium_fill():
        driver = browser_controller._get_driver()
        if not driver:
            return "Browser driver not available"
        
        try:
            pairs = [pair.strip() for pair in field_data.split(',')]
            filled_fields = []
            
            for pair in pairs:
                if ':' not in pair:
                    continue
                    
                field_name, value = pair.split(':', 1)
                field_name = field_name.strip()
                value = value.strip()
                
                # Try different selectors for the field
                selectors = [
                    (By.NAME, field_name),
                    (By.ID, field_name),
                    (By.PLACEHOLDER, field_name),
                    (By.XPATH, f"//input[@placeholder='{field_name}']"),
                    (By.XPATH, f"//input[contains(@class, '{field_name}')]")
                ]
                
                element = None
                for by, selector_value in selectors:
                    try:
                        element = WebDriverWait(driver, 3).until(
                            EC.presence_of_element_located((by, selector_value))
                        )
                        break
                    except Exception:
                        continue
                
                if element:
                    element.clear()
                    element.send_keys(value)
                    filled_fields.append(f"{field_name}: {value}")
            
            if filled_fields:
                return f"Filled fields: {', '.join(filled_fields)}"
            else:
                return "❌ No matching fields found"
                
        except Exception as e:
            return f"❌ Failed to fill form: {e}"
    
    def keyboard_fill():
        # Basic fallback: try to fill first input field
        if not PYAUTOGUI_AVAILABLE:
            return "❌ Keyboard automation not available"
        
        # Focus first input field (Tab key)
        pyautogui.press('tab')
        time.sleep(0.5)
        
        # Try to fill with first value
        pairs = [pair.strip() for pair in field_data.split(',')]
        if pairs and ':' in pairs[0]:
            _, value = pairs[0].split(':', 1)
            pyautogui.write(value.strip())
            return f"Filled first field with: {value.strip()}"
        
        return "❌ Could not parse field data"
    
    return await browser_controller._try_selenium_then_fallback(
        selenium_fill, keyboard_fill, "using keyboard navigation"
    )

@function_tool()
async def browser_extract_text(context: RunContext, selector: str = "") -> str:
    """
    Extract text from page. If no selector provided, extracts all visible text.
    """
    def selenium_extract():
        driver = browser_controller._get_driver()
        if not driver:
            return "Browser driver not available"
        
        try:
            if selector.strip():
                # Try to find specific element
                selectors = [
                    (By.ID, selector),
                    (By.CLASS_NAME, selector),
                    (By.XPATH, f"//*[contains(@class, '{selector}')]"),
                    (By.XPATH, f"//*[contains(text(), '{selector}')]")
                ]
                
                for by, value in selectors:
                    try:
                        element = WebDriverWait(driver, 5).until(
                            EC.presence_of_element_located((by, value))
                        )
                        text = element.text.strip()
                        if text:
                            return f"Extracted text: {text[:500]}{'...' if len(text) > 500 else ''}"
                    except Exception:
                        continue
                
                return f"❌ Element not found: {selector}"
            else:
                # Extract all visible text
                body = driver.find_element(By.TAG_NAME, "body")
                text = body.text.strip()
                if text:
                    return f"Page text: {text[:1000]}{'...' if len(text) > 1000 else ''}"
                else:
                    return "No text found on page"
                    
        except Exception as e:
            return f"❌ Failed to extract text: {e}"
    
    def keyboard_extract():
        if not PYAUTOGUI_AVAILABLE:
            return "❌ Keyboard automation not available"
        
        # Select all text (Ctrl+A) and copy (Ctrl+C)
        pyautogui.hotkey('ctrl', 'a')
        time.sleep(0.5)
        pyautogui.hotkey('ctrl', 'c')
        time.sleep(0.5)
        
        return "Copied page text to clipboard (using keyboard shortcuts)"
    
    return await browser_controller._try_selenium_then_fallback(
        selenium_extract, keyboard_extract, "using keyboard shortcuts"
    )

@function_tool()
async def browser_take_screenshot(context: RunContext, filename: str = "") -> str:
    """
    Take a screenshot of the current browser page.
    """
    if not filename:
        filename = f"screenshot_{int(time.time())}.png"
    
    def selenium_screenshot():
        driver = browser_controller._get_driver()
        if driver:
            try:
                screenshot_path = os.path.join(os.getcwd(), filename)
                driver.save_screenshot(screenshot_path)
                return f"Screenshot saved: {screenshot_path}"
            except Exception as e:
                return f"❌ Failed to take screenshot: {e}"
        return "Browser driver not available"
    
    def keyboard_screenshot():
        if not PYAUTOGUI_AVAILABLE:
            return "❌ Screenshot not available"
        
        # Use Windows screenshot (Win+Shift+S) or Print Screen
        try:
            pyautogui.hotkey('win', 'shift', 's')
            return "Screenshot tool activated (using Windows shortcut)"
        except Exception:
            try:
                pyautogui.press('printscreen')
                return "Screenshot taken (using Print Screen key)"
            except Exception as e:
                return f"❌ Failed to take screenshot: {e}"
    
    return await browser_controller._try_selenium_then_fallback(
        selenium_screenshot, keyboard_screenshot, "using system screenshot"
    )

@function_tool()
async def browser_close_tab(context: RunContext) -> str:
    """
    Close current browser tab.
    """
    def selenium_close():
        driver = browser_controller._get_driver()
        if driver:
            if len(driver.window_handles) > 1:
                driver.close()
                return "Closed current tab"
            else:
                return "Cannot close last tab"
        return "Browser driver not available"
    
    def keyboard_close():
        if not PYAUTOGUI_AVAILABLE:
            return "❌ Keyboard automation not available"
        
        # Close tab with Ctrl+W
        pyautogui.hotkey('ctrl', 'w')
        return "Closed current tab"
    
    return await browser_controller._try_selenium_then_fallback(
        selenium_close, keyboard_close, "using keyboard shortcut"
    )

@function_tool()
async def browser_search_youtube(context: RunContext, query: str) -> str:
    """
    Search for videos/playlists on YouTube using Personal-2 Edge.
    """
    if not query.strip():
        return "❌ Please provide a search query"
    
    try:
        # Open Edge with YouTube
        result = await open_app(None, "https://www.youtube.com")
        log.info(f"Opened Edge with YouTube: {result}")
        await asyncio.sleep(4)
        
        if not PYAUTOGUI_AVAILABLE:
            return "❌ Keyboard automation not available"
        
        # Focus on YouTube search box
        pyautogui.click(600, 100)  # Click roughly in YouTube search box area
        await asyncio.sleep(1)
        pyautogui.typewrite(query)
        await asyncio.sleep(1)
        pyautogui.press('enter')
        await asyncio.sleep(3)
        
        return f"✅ Searched YouTube for: {query} (using Personal-2 Edge)"
    except Exception as e:
        return f"❌ YouTube search failed: {e}"

@function_tool()
async def browser_play_youtube_video(context: RunContext, video_description: str = "") -> str:
    """
    Play a YouTube video using Personal-2 Edge. If no description provided, plays the first video on current page.
    """
    try:
        if video_description.strip():
            # Search for specific video first
            result = await open_app(None, "https://www.youtube.com")
            await asyncio.sleep(3)
            
            if not PYAUTOGUI_AVAILABLE:
                return "❌ Keyboard automation not available"
            
            # Search for the video
            pyautogui.click(600, 100)  # Click in search box
            await asyncio.sleep(0.5)
            pyautogui.typewrite(video_description)
            await asyncio.sleep(0.5)
            pyautogui.press('enter')
            await asyncio.sleep(3)
        
        # Click on first video thumbnail (rough position)
        pyautogui.click(400, 300)
        await asyncio.sleep(2)
        
        return f"✅ Playing YouTube video: {video_description or 'first video on page'} (using Personal-2 Edge)"
    except Exception as e:
        return f"❌ Failed to play video: {e}"

@function_tool()
async def browser_open_youtube(context: RunContext) -> str:
    """
    Open YouTube using Personal-2 Edge.
    """
    try:
        result = await open_app(None, "https://www.youtube.com")
        log.info(f"Opened Edge with YouTube: {result}")
        await asyncio.sleep(3)
        return "✅ Opened YouTube (using Personal-2 Edge)"
    except Exception as e:
        return f"❌ Failed to open YouTube: {e}"
