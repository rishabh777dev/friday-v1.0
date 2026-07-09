# 🎙️ FRIDAY — Advanced AI Voice Assistant

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.8%2B-blue?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.8+">
  <img src="https://img.shields.io/badge/Platform-Windows-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Windows Platform">
  <img src="https://img.shields.io/badge/Framework-LiveKit%20Agents-F43F5E?style=for-the-badge&logo=livekit&logoColor=white" alt="LiveKit Agents">
  <img src="https://img.shields.io/badge/GUI-PyQt6-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="PyQt6 GUI">
  <img src="https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge" alt="License">
</p>

---

**FRIDAY** (Female Replacement Intelligent Digital Assistant Youth) is an advanced, multi-modal AI voice assistant inspired by Tony Stark's legendary AI from Iron Man. Powered by the **Google Gemini Realtime API** and **LiveKit Agents**, FRIDAY features a stunning, reactive 3D particle sphere interface that visualizes audio frequencies in real-time, bringing the voice assistant to life on your desktop.

FRIDAY doesn't just talk; she controls your system, automates browsers, manages your Spotify library, schedules reminders, sends emails, and supports you with a smart, classy, and playfully charming personality.

---

## ⚙️ Architecture & System Flow

Below is the conceptual architecture of how the FRIDAY components interact in real-time:

```mermaid
graph TD
    User([🗣️ User / Mic Input]) -->|Real-time Audio| UI[🎨 PyQt6 3D Particle Sphere]
    User -->|Voice Stream| Agent[🤖 LiveKit Voice Agent]
    
    UI -->|Frequency Analysis| Visuals[✨ Reactive Particle Animations]
    
    Agent <-->|Gemini Live Bidirectional API| LLM[🧠 Google Realtime Model]
    Agent -->|Invokes Tools| Skills{🛠️ Skills & Integrations}
    
    Skills -->|Selenium Driver| Web[🌐 Browser Automation - Edge/Brave]
    Skills -->|Spotify Web API| Spotify[🎵 Music Control]
    Skills -->|PyAutoGUI / Win32| OS[🖥️ OS & Desktop Automation]
    Skills -->|SMTP Service| Gmail[📧 Gmail Dispatcher]
    Skills -->|OpenWeather API| Tools[🌤️ Weather & Reminders]
```

---

## 🌟 Core Features

### 1. 🎤 Real-Time Voice Interaction
*   Powered by the low-latency **Google Realtime API (Gemini Live)**.
*   Natural voice conversations, interruption handling, and ambient noise filtering.
*   A responsive **PyQt6 3D Particle Sphere UI** that breathes, pulses, and moves dynamically based on microphone input.

### 2. 🎵 Spotify Control & Music Intelligence
*   **API Control Mode**: Authenticates with Spotify Web API to search, queue, play/pause, adjust volume, play specific playlists, and check current track status.
*   **Media Key Fallback**: If offline or unauthenticated, controls playback using system media keys.

### 3. 🌐 Browser Automation (Edge & Brave)
*   Fully automated web browsing powered by Selenium.
*   Hands-free Google searches, YouTube playback, scrolling, page refreshes, and form interactions.
*   Pre-configured profile integration (e.g., Microsoft Edge `Personal-2`).

### 4. 🖥️ OS & File System Management
*   App launcher/terminator (e.g., launch VS Code, close Chrome).
*   Mouse & keyboard automation (clicks, typing, shortcuts).
*   File operations: Create, delete, rename, and open files/folders.

### 5. ⏰ Productivity & Utilities
*   **Reminders**: Desktop notifications scheduled using natural language.
*   **Emailing**: Send emails directly using secure Gmail SMTP.
*   **Weather Info**: Real-time weather lookup for any city.

---

## 🎭 Personality & Persona

FRIDAY is configured to be more than a utility:
*   **Classy & Sarcastic**: Responds with wit, occasional tease, and absolute competence.
*   **Personalized**: Addresses you as **"sir"** with custom name configurations.
*   **Multi-Domain Expert**: Tailors advice for programming, technology, health, finance, philosophy, and fashion.

---

## 📁 Project Directory Structure

Here is an overview of the key directories and files:

*   [run_friday.py](file:///D:/Friday_v1/run_friday.py) — **Main Integrated Entrypoint**: Launches both the PyQt6 3D Particle UI and the LiveKit voice agent in background.
*   [launcher.py](file:///D:/Friday_v1/launcher.py) — **Interactive Terminal Launcher** to run individual components or integrated mode.
*   [main.py](file:///D:/Friday_v1/main.py) — 3D Particle Sphere visualizer module (PyQt6 standalone).
*   [gui.py](file:///D:/Friday_v1/gui.py) — Reactive GUI elements, audio listener, and visualization math.
*   [frontend_server.py](file:///D:/Friday_v1/frontend_server.py) — Local server to serve LiveKit frontend elements.
*   [core/](file:///D:/Friday_v1/core) — Contains core agent logic, LiveKit setups, and prompt configurations.
*   [skills/](file:///D:/Friday_v1/skills) — Contains tool groups like browser automation, Spotify integrations, and system controls.
*   [tools/](file:///D:/Friday_v1/tools) — Low-level APIs for email, system processes, and weather lookup.
*   [prompts/](file:///D:/Friday_v1/prompts) — Persona guidelines, instruction sets, and contact templates.
*   [requirements.txt](file:///D:/Friday_v1/requirements.txt) — Dependency list.

---

## 🚀 Installation & Setup

### Prerequisites
*   **Windows 10/11** (recommended & fully supported for pywin32 shortcuts)
*   **Python 3.8+**
*   Google Chrome, Microsoft Edge, or Brave Browser installed.

### 1. Clone & Navigate
```bash
git clone https://github.com/rishabh777dev/friday-v1.0.git
cd Friday_v1
```

### 2. Set Up Virtual Environment
```bash
python -m venv .venv
.venv\Scripts\activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables
Create a file named `.env` in the root directory. Paste and fill in your keys:
```env
# Google API Key (Required for Voice Agent)
GOOGLE_API_KEY=your_gemini_api_key_here

# Gmail Configuration (Required for Email actions)
GMAIL_USER=your-email@example.com
GMAIL_APP_PASSWORD=your_gmail_app_password

# Spotify API Configuration (Optional)
SPOTIFY_CLIENT_ID=your_spotify_client_id
SPOTIFY_CLIENT_SECRET=your_spotify_client_secret
SPOTIFY_REDIRECT_URI=http://localhost:8080/callback
```

> [!TIP]
> **To get a Google API Key**: Go to [Google AI Studio](https://aistudio.google.com/), generate a new API key, and make sure it has access to Gemini 2.0 Live/Flash models.
>
> **To get a Gmail App Password**: Enable 2FA in your Google Account settings, go to App Passwords, and generate a new password under "Mail".

### 5. Setup User Contacts
Create or modify [prompts/user_data.txt](file:///D:/Friday_v1/prompts/user_data.txt) to define quick email recipients:
```txt
# Emails
contact_alias: contact-email@example.com
```

---

## 📖 Usage Instructions

### 1. Integrated UI + Agent (Recommended ⭐)
Run this command to start the full experience:
```bash
python run_friday.py
```
*   **Visual Interface**: Starts the 3D particle sphere that listens to your microphone and pulses reactively.
*   **Agent Process**: Runs the LiveKit Agent in the background ready to connect and converse.
*   *Press `ESC` to exit gracefully.*

### 2. Interactive Launcher
Use the launcher to select specific run configurations:
```bash
python launcher.py
```
This presents a menu:
1.  `UI Only` — Only launch the PyQt6 3D visualizer.
2.  `Agent Only` — Start the LiveKit voice connection agent.
3.  `Integrated` — Run both components in the same process.

Alternatively, use CLI flags:
```bash
python launcher.py --integrated   # Run UI + Agent
python launcher.py --ui           # Run UI only
python launcher.py --agent        # Run Agent only
```

---

## 💬 Conversation Commands Examples

*   **Spotify**:
    *   *"Play some lo-fi beats on Spotify."*
    *   *"Next track, please."*
    *   *"Set volume to 70%."*
    *   *"Create a new playlist called Morning Vibes."*
*   **Browser**:
    *   *"Open youtube.com and search for coding ASMR."*
    *   *"Search Google for today's AI news."*
    *   *"Scroll down a bit."*
*   **System Automation**:
    *   *"Launch VS Code."*
    *   *"Close Chrome."*
    *   *"Open my Downloads folder."*
*   **Productivity**:
    *   *"Remind me to take a water break in 30 minutes."*
    *   *"Send an email to contact_alias saying I'll be late for the meeting."*
    *   *"What's the weather like in New York?"*

---

## 🧪 Testing Modules

Run individual tests to verify system setups:
```bash
# Test general browser automation
python test_browser.py

# Test advanced browser workflows
python test_dynamic_browser.py

# Test Microsoft Edge profile automation
python test_edge_simple.py
```

---

## 🐛 Troubleshooting & Known Issues

*   **LiveKit / Gemini API model mismatch**:
    If you see errors regarding `models/gemini-2.0-flash-live-001 is not found`, upgrade your python packages to the latest versions:
    ```bash
    pip install --upgrade livekit-plugins-google livekit
    ```
*   **Spotify Web API Redirect**:
    Make sure `http://localhost:8080/callback` is added under **Redirect URIs** in your [Spotify Developer Dashboard](https://developer.spotify.com/dashboard).
*   **Gmail Authentication**:
    If emails fail to send, ensure that you are using a 16-character **App Password** and NOT your normal Gmail password.

---

## 🤝 Contributing & License

This is a personal assistant project. Feel free to fork, customize the personality prompts, and add your own custom skills!

*   **Inspiration**: Marvel's Iron Man (FRIDAY)
*   **License**: [MIT License](LICENSE)
*   **GitHub Repository**: [friday-v1.0](https://github.com/rishabh777dev/friday-v1.0)

