# Spotify and Browser Interaction Setup Instructions

## Overview
Friday now has advanced Spotify and browser interaction capabilities! Here's how to set everything up:

## Spotify Setup (Optional - for advanced features)

### 1. Create Spotify App
1. Go to [Spotify Developer Dashboard](https://developer.spotify.com/dashboard)
2. Log in with your Spotify account
3. Click "Create App"
4. Fill in:
   - App name: "Friday Assistant"
   - App description: "AI assistant for Spotify control"
   - Redirect URI: `http://localhost:8080/callback`
5. Save and note down your Client ID and Client Secret

### 2. Set Environment Variables
Add these to your `.env` file:
```
SPOTIFY_CLIENT_ID=your_client_id_here
SPOTIFY_CLIENT_SECRET=your_client_secret_here
SPOTIFY_REDIRECT_URI=http://localhost:8080/callback
```

**Note:** If you don't set these, Friday will still work with basic keyboard shortcuts!

## Browser Setup (Automatic)

The browser automation will automatically detect and use:
1. **Brave Browser** (preferred) - Uses Chrome WebDriver
2. **Microsoft Edge** (fallback) - Uses Edge WebDriver

**Browser Detection:**
- Automatically finds Brave at standard installation paths
- Falls back to Edge if Brave is not found
- Handles browser drivers automatically
- Enhanced anti-detection features for better compatibility

**No additional setup required** - it handles browser drivers automatically!

## Available Commands

### Spotify Commands
- "Play/pause Spotify" - Toggle playback
- "Next song" / "Previous song" - Track navigation
- "Set Spotify volume to 50" - Adjust volume (0-100)
- "Search and play [song name]" - Find and play music
- "What's playing?" - Get current track info
- "Create a playlist called [name]" - Make new playlist

### Browser Commands
- "Open [website]" - Navigate to URL
- "Google search [query]" - Search Google
- "Search YouTube for [query]" - Search YouTube videos/playlists
- "Open YouTube" - Open YouTube in browser
- "Play YouTube video [description]" - Play specific video or first video on page
- "Go back" / "Go forward" / "Refresh page" - Navigation
- "Click [element]" - Click page elements
- "Fill form [field:value]" - Fill web forms
- "Take screenshot" - Capture page
- "Close tab" - Close current tab

## Fallback Behavior

Both modules use intelligent fallback:
1. **Primary method**: API/Selenium automation
2. **Fallback method**: Keyboard shortcuts
3. **User notification**: Always reports which method was used

## Troubleshooting

### Spotify Issues
- If API fails, Friday will use keyboard shortcuts automatically
- Make sure Spotify is installed and running
- Check environment variables are set correctly

### Browser Issues
- If Selenium fails, Friday will use keyboard shortcuts
- Make sure you have Chrome, Edge, or Firefox installed
- Browser drivers are managed automatically

## Installation

Install the new dependencies:
```bash
pip install -r requirements.txt
```

## 🔄 **Dynamic Workflow Examples**

### **Complete Research Workflow:**
```
You: "Search Harvard CS50 on Google"
Friday: Opens Brave → Searches Google → Shows results

You: "Now play CS50 playlist on YouTube"  
Friday: Switches to YouTube → Searches CS50 playlist → Plays first video
```

### **Learning Session:**
```
You: "Open YouTube and search for Python tutorials"
Friday: Opens YouTube → Searches Python tutorials

You: "Play the first video"
Friday: Clicks and plays the first tutorial video
```

### **Research & Entertainment:**
```
You: "Search for machine learning on Google"
Friday: Opens browser → Searches Google

You: "Now find some ML videos on YouTube"
Friday: Navigates to YouTube → Searches ML videos
```

## 💡 **Pro Tips**

1. **Session Persistence**: Friday maintains the same browser session across commands
2. **Smart Context**: Remembers what you're doing and continues in the same browser
3. **Seamless Transitions**: Can switch between Google search and YouTube without losing context
4. **Multiple Devices**: You can control Spotify on any device where you're logged in
5. **Playlist Management**: Friday can create and modify playlists
6. **Smart Search**: "Play workout music" will search for relevant playlists
7. **Fallback Mode**: Even without API, Friday uses keyboard shortcuts

That's it! Friday is ready to interact with Spotify and browsers like a real human! 🎵🌐
