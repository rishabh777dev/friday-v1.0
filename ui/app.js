document.addEventListener('DOMContentLoaded', () => {
  const orb = new ThinkingOrb('orb-canvas');
  const container = document.getElementById('island-container');
  const badgeDot = document.getElementById('badge-dot');
  const badgeText = document.getElementById('badge-text');
  const drawer = document.getElementById('drawer');
  const transcriptEl = document.getElementById('live-transcript');
  const toolChip = document.getElementById('tool-chip');
  const toolNameEl = document.getElementById('tool-name');
  const bars = document.querySelectorAll('.bar');

  let isExpanded = false;

  // Toggle drawer expand/collapse on click
  container.addEventListener('click', () => {
    isExpanded = !isExpanded;
    drawer.classList.toggle('hidden', !isExpanded);
  });

  // State Management
  function setAgentState(state, text, toolInfo) {
    orb.setState(state);
    
    // Update dot color class
    badgeDot.className = `dot ${state}`;
    badgeText.innerText = state === 'breathing' ? 'FRIDAY' : state.toUpperCase();

    if (text) {
      transcriptEl.innerText = text;
      // Auto expand on active voice
      if (state === 'composing' || state === 'speaking' || state === 'working') {
        drawer.classList.remove('hidden');
      }
    }

    if (toolInfo) {
      toolChip.classList.remove('hidden');
      toolNameEl.innerText = toolInfo;
    } else {
      toolChip.classList.add('hidden');
    }
  }

  // Audio Visualizer Bar Animation Loop
  function updateVisualizer(level) {
    orb.setAudioLevel(level);
    bars.forEach((bar, i) => {
      const h = Math.max(3, Math.min(16, (level * 18) * (0.6 + (i % 2) * 0.4)));
      bar.style.height = `${h}px`;
    });
  }

  // Connect to Friday WebSocket Server
  function connectWebSocket() {
    const ws = new WebSocket('ws://127.0.0.1:8765');

    ws.onopen = () => {
      console.log('⚡ Connected to Friday Live Engine');
      setAgentState('breathing', 'Online and ready, Sir.');
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);

        if (data.type === 'state') {
          setAgentState(data.state, data.text, data.tool);
        } else if (data.type === 'audio_level') {
          updateVisualizer(data.level || 0);
        }
      } catch (err) {
        console.debug('WS parse:', err);
      }
    };

    ws.onclose = () => {
      setAgentState('connecting', 'Reconnecting to Friday...');
      setTimeout(connectWebSocket, 2000);
    };

    ws.onerror = () => {
      ws.close();
    };
  }

  connectWebSocket();

  // Simulated idle visualizer wave
  setInterval(() => {
    if (orb.state === 'breathing') {
      const idleWave = 0.15 + Math.sin(Date.now() / 400) * 0.1;
      updateVisualizer(idleWave);
    }
  }, 100);
});
