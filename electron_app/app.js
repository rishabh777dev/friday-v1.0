// Official Thinking Orbs integration in Electron
const engine = require('thinking-orbs/dist/engine.cjs');
const { resolvePreset, MODE_DRAWS, STATE_TO_MODE } = engine;

const STATE_COLORS = {
  idle: '#38bdf8',       // Sky Cyan
  breathing: '#38bdf8',  // Sky Cyan
  speaking: '#38bdf8',   // Sky Cyan
  listening: '#22c55e',  // Emerald Green
  solving: '#c084fc',    // Purple Violet
  thinking: '#c084fc',   // Purple Violet
  working: '#eab308',    // Golden Amber
  searching: '#60a5fa',  // Electric Blue
  connecting: '#38bdf8'  // Cyan
};

class OfficialOrbRenderer {
  constructor(canvasId, initialSize = 64) {
    this.canvas = document.getElementById(canvasId);
    this.ctx = this.canvas.getContext('2d');
    this.size = initialSize;
    this.state = 'breathing';
    this.isDark = false; // false = Bright luminescent ink for dark background
    this.speed = 1.0;
    this.running = true;

    this.dpr = Math.min(2, window.devicePixelRatio || 1);
    this.canvas.width = Math.round(this.size * this.dpr);
    this.canvas.height = Math.round(this.size * this.dpr);

    this._resolve();
    this._startLoop();
  }

  _resolve() {
    let s = (this.state || 'breathing').toLowerCase();
    if (s === 'idle') s = 'breathing';
    if (s === 'speaking') s = 'breathing';
    if (s === 'thinking') s = 'solving';
    if (!STATE_TO_MODE[s]) s = 'breathing';

    this.resolved = resolvePreset(s, this.size);
    this.drawFn = MODE_DRAWS[this.resolved.mode];
  }

  setState(newState) {
    if (this.state !== newState) {
      this.state = newState;
      this._resolve();
    }
  }

  _startLoop() {
    const render = () => {
      if (this.running && this.drawFn) {
        this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
        this.ctx.clearRect(0, 0, this.size, this.size);

        const w = this.resolved.speed * this.speed;
        const timeSec = (performance.now() / 1000.0) * w;
        
        // Render official Thinking Orb frame
        this.drawFn(this.ctx, this.size, timeSec, this.isDark, this.resolved.opts);
      }
      requestAnimationFrame(render);
    };
    requestAnimationFrame(render);
  }
}

document.addEventListener('DOMContentLoaded', () => {
  const container = document.getElementById('island-container');
  const statusLabel = document.getElementById('status-text');
  const activityDots = document.getElementById('activity-dots');
  const orb = new OfficialOrbRenderer('orb-canvas', 64);

  // Dynamic Island State Updater
  function updateUIState(state, text, tool) {
    const s = (state || 'breathing').toLowerCase();
    orb.setState(s);

    const activeColor = STATE_COLORS[s] || '#38bdf8';
    if (activityDots) {
      activityDots.style.setProperty('--dot-color', activeColor);
    }

    if (s === 'idle' || s === 'breathing' || s === 'listening') {
      container.className = 'collapsed';
      statusLabel.innerText = '';
    } else {
      container.className = 'expanded';
      if (tool) {
        statusLabel.innerText = tool.toUpperCase();
      } else if (s === 'speaking') {
        statusLabel.innerText = 'SPEAKING';
      } else if (s === 'searching' || s === 'screen') {
        statusLabel.innerText = 'SEARCHING';
      } else if (s === 'working' || s === 'open_app') {
        statusLabel.innerText = 'WORKING';
      } else if (s === 'solving' || s === 'thinking') {
        statusLabel.innerText = 'THINKING';
      } else {
        statusLabel.innerText = s.toUpperCase();
      }
    }
  }

  // Initial State: Start with official breathing orb immediately
  updateUIState('breathing', '', '');

  // Connect to Friday WebSocket Server
  function connectWebSocket() {
    const ws = new WebSocket('ws://127.0.0.1:8765');

    ws.onopen = () => {
      console.log('⚡ Connected to Friday Live Voice Engine');
      updateUIState('breathing', '', '');
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data.type === 'state') {
          updateUIState(data.state, data.text, data.tool);
        }
      } catch (err) {
        console.debug('WS parse error:', err);
      }
    };

    ws.onclose = () => {
      setTimeout(connectWebSocket, 2000);
    };

    ws.onerror = () => {
      ws.close();
    };
  }

  connectWebSocket();
});
