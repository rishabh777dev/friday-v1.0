import React, { useState, useEffect, useLayoutEffect, useRef } from 'react';
import { Room, RoomEvent, Track, AudioPresets } from 'livekit-client';
import { ThinkingOrb } from 'thinking-orbs';
import { FridaySketchCanvas } from './FridaySketchCanvas';
import { ControlPanel } from './ControlPanel';
import './App.css';

const DEFAULT_CONFIG = {
  audioDucking: true,
  cursorGlideSpeed: 550,
  persistentInjector: true,
  writingContext: 'concise',
  selectedVoice: 'Aoede',
};

function loadSavedConfig() {
  try {
    const raw = localStorage.getItem('friday_agui_config');
    if (raw) return { ...DEFAULT_CONFIG, ...JSON.parse(raw) };
  } catch (e) {}
  return DEFAULT_CONFIG;
}

const Icon = ({ name }) => {
  const props = { width: 13, height: 13, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true };
  if (name === 'chat') return <svg {...props}><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>;
  if (name === 'sketch') return <svg {...props}><path d="M12 19l7-7 3 3-7 7-3-3z"/><path d="M18 13l-1.5-7.5L2 2l3.5 14.5L13 18l5-5z"/></svg>;
  if (name === 'settings') return <svg {...props}><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>;
  if (name === 'scan') return <svg {...props}><path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><circle cx="12" cy="12" r="3"/></svg>;
  if (name === 'erase') return <svg {...props}><path d="M20 20H7L3 16c-.8-.8-.8-2 0-2.8L13.4 2.8c.8-.8 2-.8 2.8 0L21 7.6c.8.8.8 2 0 2.8L11 20"/></svg>;
  if (name === 'mic-off') return <svg {...props}><line x1="1" y1="1" x2="23" y2="23"/><path d="M9 9v3a3 3 0 0 0 5.12 2.12M15 9.34V4a3 3 0 0 0-5.94-.6"/><path d="M17 16.95A7 7 0 0 1 5 12v-2m14 0v2a7 7 0 0 1-.11 1.23"/></svg>;
  if (name === 'mic') return <svg {...props}><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/></svg>;
  if (name === 'cursor') return <svg {...props}><path d="M3 3l7.07 16.97 2.51-7.39 7.39-2.51L3 3z"/></svg>;
  if (name === 'chev-up') return <svg {...props} width={11} height={11}><polyline points="18 15 12 9 6 15"/></svg>;
  return <svg {...props} width={11} height={11}><polyline points="6 9 12 15 18 9"/></svg>;
};

const VALID_ORB_STATES = new Set([
  'working',
  'searching',
  'solving',
  'listening',
  'connecting',
  'weaving',
  'composing',
  'breathing',
  'shaping',
]);

class OrbErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    if (this.state.hasError) {
      return <span className="orb-fallback-dot" aria-hidden="true" />;
    }
    return this.props.children;
  }
}

class RootErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    if (this.state.hasError) {
      return (
        <div
          id="top-notch-card"
          className="notch-collapsed"
          data-state="muted"
          onMouseEnter={() => window.livekitBridge?.setMainIgnoreMouse?.(false)}
          onMouseLeave={() => window.livekitBridge?.setMainIgnoreMouse?.(true)}
        >
          <div className="notch-header collapsed" onClick={() => this.setState({ hasError: false })}>
            <div className="notch-center-unit">
              <span className="orb-fallback-dot" aria-hidden="true" />
              <span className="status-badge">Recover HUD</span>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

function FridayHudApp() {
  const [currentAction, setCurrentAction] = useState('breathing');
  const [orbState, setOrbState] = useState('breathing');
  const [toolLabel, setToolLabel] = useState('');
  const [isCardExpanded, setIsCardExpanded] = useState(false);
  const [renderBody, setRenderBody] = useState(false);
  const [pillWidth, setPillWidth] = useState(210);
  const [activeTab, setActiveTab] = useState('live');
  const [transcript, setTranscript] = useState('Online and standing by...');
  const [feed, setFeed] = useState([]);
  const [bridgeConnected, setBridgeConnected] = useState(false);
  const [webrtcStatus, setWebrtcStatus] = useState('connecting');
  const [liveSketch, setLiveSketch] = useState(null);
  const [hasUnreadSketch, setHasUnreadSketch] = useState(false);
  const [overlayCount, setOverlayCount] = useState(0);
  const [config, setConfig] = useState(loadSavedConfig);
  const [commandInput, setCommandInput] = useState('');
  const [dprValue, setDprValue] = useState(window.devicePixelRatio || 1);
  const [orbAudioLevel, setOrbAudioLevel] = useState(0);

  const wsRef = useRef(null);
  const roomRef = useRef(null);
  const audioElementsRef = useRef(new Map());
  const audioCtxRef = useRef(null);
  const speakerGainRef = useRef(null);
  const speakerAnalyserRef = useRef(null);
  const speakerSourcesRef = useRef(new Map());
  const micAnalyserRef = useRef(null);
  const micSourceRef = useRef(null);
  const bargeStartRef = useRef(0);
  const lastBargeSentRef = useRef(0);
  const duckedByBargeRef = useRef(false);
  const collapseTimerRef = useRef(null);
  const expandFrameRef = useRef(null);
  const notchCenterRef = useRef(null);
  const overlayTimersRef = useRef(new Set());
  const configRef = useRef(config);
  const actionRef = useRef(currentAction);
  const activeTabRef = useRef(activeTab);
  const rtcReconnectRef = useRef(null);
  const initWebRtcFnRef = useRef(null);
  const feedEndRef = useRef(null);

  useEffect(() => {
    configRef.current = config;
  }, [config]);

  useEffect(() => {
    actionRef.current = currentAction;
  }, [currentAction]);

  useEffect(() => {
    activeTabRef.current = activeTab;
    if (activeTab === 'sketch') setHasUnreadSketch(false);
  }, [activeTab]);

  useEffect(() => {
    if (activeTab === 'live' && isCardExpanded && feedEndRef.current) {
      feedEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [feed, activeTab, isCardExpanded]);

  const toggleNotchCard = (expand) => {
    const nextState = expand !== undefined ? expand : !isCardExpanded;
    if (collapseTimerRef.current) {
      clearTimeout(collapseTimerRef.current);
      collapseTimerRef.current = null;
    }
    if (expandFrameRef.current) {
      cancelAnimationFrame(expandFrameRef.current);
      expandFrameRef.current = null;
    }

    if (nextState) {
      setRenderBody(true);
      if (window.livekitBridge?.setNotchSize) {
        window.livekitBridge.setNotchSize({ width: 680, height: 575 });
      }
      expandFrameRef.current = requestAnimationFrame(() => {
        expandFrameRef.current = null;
        setIsCardExpanded(true);
      });
    } else {
      setIsCardExpanded(false);
      collapseTimerRef.current = setTimeout(() => {
        collapseTimerRef.current = null;
        setRenderBody(false);
        if (window.livekitBridge?.setNotchSize) {
          window.livekitBridge.setNotchSize({ width: 420, height: 84 });
        }
      }, 470);
    }
  };

  const ensureAudioPipeline = () => {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    if (!audioCtxRef.current || audioCtxRef.current.state === 'closed') {
      const ctx = new AC({ latencyHint: 'interactive' });
      const gain = ctx.createGain();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      analyser.smoothingTimeConstant = 0.65;
      gain.gain.value = (actionRef.current === 'muted' || actionRef.current === 'standby') ? 0 : 1;
      gain.connect(analyser);
      analyser.connect(ctx.destination);
      audioCtxRef.current = ctx;
      speakerGainRef.current = gain;
      speakerAnalyserRef.current = analyser;
    }
    if (audioCtxRef.current.state === 'suspended') {
      audioCtxRef.current.resume().catch(() => {});
    }
    return audioCtxRef.current;
  };

  const setSpeakerGainSmooth = (targetGain, fadeSec = 0.04) => {
    const ctx = audioCtxRef.current;
    const g = speakerGainRef.current;
    if (!ctx || !g) return;
    try {
      const now = ctx.currentTime;
      g.gain.cancelScheduledValues(now);
      g.gain.setValueAtTime(g.gain.value, now);
      g.gain.linearRampToValueAtTime(targetGain, now + fadeSec);
    } catch (_) {}
  };

  const sendUiAction = (action, extra = {}) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'ui_action', action, ...extra }));
    }
  };

  const handleUpdateConfig = (nextConfig) => {
    configRef.current = nextConfig;
    setConfig(nextConfig);
    try {
      localStorage.setItem('friday_agui_config', JSON.stringify(nextConfig));
    } catch (e) {}
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'ui_config', config: nextConfig }));
    }
  };

  const clearOverlayTimers = () => {
    overlayTimersRef.current.forEach((tid) => clearTimeout(tid));
    overlayTimersRef.current.clear();
  };

  useEffect(() => {
    let disposed = false;
    let wsReconnect = null;
    let rtcAttempt = 0;

    const unsubDisplay = window.livekitBridge?.onDisplayMetricsChanged?.((info) => {
      if (info?.scaleFactor) setDprValue(info.scaleFactor);
    });

    const unsubTray = window.livekitBridge?.onTrayAction?.((trayAct) => {
      if (disposed) return;
      if (trayAct === 'toggle_mute') {
        sendUiAction('toggle_mute');
      } else if (trayAct === 'open_controls') {
        setActiveTab('settings');
        toggleNotchCard(true);
      } else if (trayAct === 'clear_drawings') {
        sendUiAction('clear_drawings');
        clearOverlayTimers();
        setOverlayCount(0);
      }
    });

    function connectLocalBridge() {
      if (disposed) return;
      try {
        const ws = new WebSocket('ws://127.0.0.1:8765');
        wsRef.current = ws;

        ws.onopen = () => {
          if (disposed) {
            ws.close();
            return;
          }
          setBridgeConnected(true);
          console.log('[Friday Bridge]: Connected to backend bridge');
        };

        ws.onmessage = (event) => {
          if (disposed) return;
          try {
            const data = JSON.parse(event.data);

            if (data.type === 'state') {
              const rawState = (data.state || 'breathing').toLowerCase();
              const tool = data.tool || '';
              setToolLabel(tool);
              setCurrentAction(rawState);

              if (rawState === 'listening') {
                setOrbState('listening');
              } else if (rawState === 'speaking') {
                setOrbState('composing');
                if (data.text) setTranscript(data.text);
              } else if (rawState === 'solving' || rawState === 'thinking') {
                setOrbState('solving');
                if (data.text) setTranscript(data.text);
              } else if (rawState === 'searching' || rawState === 'screen') {
                setOrbState('searching');
              } else if (rawState === 'working' || rawState === 'open_app') {
                setOrbState('working');
              } else if (rawState === 'muted' || rawState === 'standby') {
                setOrbState('breathing');
                if (data.text) setTranscript(data.text);
              } else {
                setOrbState('breathing');
                if (data.text) setTranscript(data.text);
              }

              const isSilent = rawState === 'muted' || rawState === 'standby';
              if (isSilent) {
                duckedByBargeRef.current = false;
                setSpeakerGainSmooth(0.0, 0.04);
              } else if (rawState === 'speaking' || !duckedByBargeRef.current) {
                duckedByBargeRef.current = false;
                setSpeakerGainSmooth(1.0, 0.03);
              }
              audioElementsRef.current.forEach((el) => {
                try {
                  el.muted = speakerSourcesRef.current.size > 0 ? true : isSilent;
                } catch (e) {}
              });
            } else if (data.type === 'ui_config' && data.config) {
              const merged = { ...DEFAULT_CONFIG, ...data.config };
              configRef.current = merged;
              setConfig(merged);
              try {
                localStorage.setItem('friday_agui_config', JSON.stringify(merged));
              } catch (e) {}
            } else if (data.type === 'transcript') {
              const role = data.role || 'assistant';
              const text = (data.text || '').trim();
              if (text) {
                setTranscript(text);
                setFeed((prev) => [...prev.slice(-39), {
                  id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
                  role,
                  text,
                  ts: data.ts || '',
                }]);
              }
            } else if (data.type === 'sketch_card') {
              if (data.code) {
                setLiveSketch({ code: data.code, title: data.title || 'Live Sketch' });
                if (activeTabRef.current !== 'sketch') {
                  setHasUnreadSketch(true);
                }
              }
            } else if (data.type === 'overlay_draw') {
              const rawAct = String(data.action || '').toLowerCase();
              let dur = Number(data.duration) || 8;
              if (rawAct === 'solar_system') dur = Math.max(dur, 25);
              else if (rawAct === 'teach' || rawAct === 'paper_board') dur = Math.max(dur, 45);
              else if (rawAct === 'sketch') dur = Math.max(dur, 18);
              else if (rawAct === 'board_edit') dur = 20;
              else if (rawAct === 'laser') dur = Math.min(dur, 6);
              else if (rawAct === 'click' || rawAct === 'double_click' || rawAct === 'right_click') dur = Math.min(dur, 1.5);
              else if (rawAct === 'type' || rawAct === 'hotkey') dur = Math.min(dur, 1.8);

              setOverlayCount((c) => c + 1);
              const tid = setTimeout(() => {
                overlayTimersRef.current.delete(tid);
                if (!disposed) setOverlayCount((c) => Math.max(0, c - 1));
              }, dur * 1000);
              overlayTimersRef.current.add(tid);
            } else if (data.type === 'overlay_clear') {
              clearOverlayTimers();
              setOverlayCount(0);
            } else if (data.type === 'command') {
              if (data.command === 'toggle_visibility' && window.livekitBridge?.toggleNotchVisibility) {
                window.livekitBridge.toggleNotchVisibility();
              } else if ((data.command === 'overlay_clear' || data.command === 'clear_screen')) {
                clearOverlayTimers();
                setOverlayCount(0);
              } else if (data.command === 'audio_onset') {
                const isSilentNow = actionRef.current === 'muted' || actionRef.current === 'standby';
                if (!isSilentNow) {
                  duckedByBargeRef.current = false;
                  setSpeakerGainSmooth(1.0, 0.025);
                }
              }
            }
          } catch (err) {}
        };

        ws.onclose = () => {
          setBridgeConnected(false);
          if (!disposed) {
            wsReconnect = setTimeout(connectLocalBridge, 1200);
          }
        };

        ws.onerror = () => {
          try { ws.close(); } catch (e) {}
        };
      } catch (e) {
        setBridgeConnected(false);
        if (!disposed) {
          wsReconnect = setTimeout(connectLocalBridge, 1200);
        }
      }
    }

    connectLocalBridge();

    async function initLiveKitWebRTC() {
      if (!window.livekitBridge?.getToken) return;
      if (rtcReconnectRef.current) {
        clearTimeout(rtcReconnectRef.current);
        rtcReconnectRef.current = null;
      }
      if (roomRef.current) {
        try { roomRef.current.disconnect(); } catch (e) {}
        roomRef.current = null;
      }
      try {
        setWebrtcStatus('connecting');
        const { token, url, error } = await window.livekitBridge.getToken('friday-room', 'rishi-user');
        if (disposed) return;
        if (!token || !url) {
          setWebrtcStatus(error ? 'config-error' : 'offline');
          return;
        }

        const room = new Room({
          adaptiveStream: false,
          dynacast: false,
          publishDefaults: {
            dtx: false,
            red: true,
            audioPreset: AudioPresets.music,
          },
          audioCaptureDefaults: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
            voiceIsolation: false,
          },
        });
        if (disposed) {
          room.disconnect();
          return;
        }
        roomRef.current = room;

        room.on(RoomEvent.ConnectionStateChanged, (st) => {
          if (!disposed) setWebrtcStatus(String(st));
        });

        room.on(RoomEvent.TrackSubscribed, (track) => {
          if (disposed || track.kind !== Track.Kind.Audio) return;
          const sid = track.sid || `${track.name}_${Date.now()}`;
          if (audioElementsRef.current.has(sid)) return;
          try {
            if (typeof track.setPlayoutDelay === 'function') {
              track.setPlayoutDelay(0.08);
            }
          } catch (e) {}
          const audioElement = track.attach();
          audioElement.autoplay = true;
          audioElement.playsInline = true;
          let routedWebAudio = false;
          try {
            const ctx = ensureAudioPipeline();
            if (ctx && speakerGainRef.current && track.mediaStreamTrack) {
              const stream = new MediaStream([track.mediaStreamTrack]);
              const srcNode = ctx.createMediaStreamSource(stream);
              srcNode.connect(speakerGainRef.current);
              speakerSourcesRef.current.set(sid, srcNode);
              routedWebAudio = true;
            }
          } catch (_) {}
          // Keep muted DOM element attached so Chromium drains WebRTC playout buffer cleanly without double audio
          audioElement.volume = routedWebAudio ? 0 : 1.0;
          audioElement.muted = routedWebAudio ? true : (actionRef.current === 'muted' || actionRef.current === 'standby');
          document.body.appendChild(audioElement);
          audioElementsRef.current.set(sid, audioElement);
          audioElement.play().catch(() => {});
        });

        room.on(RoomEvent.TrackUnsubscribed, (track) => {
          if (track.kind === Track.Kind.Audio) {
            const sid = track.sid;
            if (sid && speakerSourcesRef.current.has(sid)) {
              try { speakerSourcesRef.current.get(sid).disconnect(); } catch (e) {}
              speakerSourcesRef.current.delete(sid);
            }
            if (sid && audioElementsRef.current.has(sid)) {
              const oldEl = audioElementsRef.current.get(sid);
              audioElementsRef.current.delete(sid);
              try { oldEl.remove(); } catch (e) {}
            }
            const detached = track.detach();
            detached.forEach((el) => {
              try { el.remove(); } catch (e) {}
            });
          }
        });

        room.on(RoomEvent.LocalTrackPublished, (pub) => {
          const track = pub?.track;
          if (disposed || !track || track.kind !== Track.Kind.Audio || !track.mediaStreamTrack) return;
          try {
            const ctx = ensureAudioPipeline();
            if (!ctx) return;
            if (micSourceRef.current) {
              try { micSourceRef.current.disconnect(); } catch (_) {}
            }
            const micStream = new MediaStream([track.mediaStreamTrack]);
            const micSrc = ctx.createMediaStreamSource(micStream);
            const micAn = ctx.createAnalyser();
            micAn.fftSize = 256;
            micSrc.connect(micAn);
            micSourceRef.current = micSrc;
            micAnalyserRef.current = micAn;
          } catch (_) {}
        });

        room.on(RoomEvent.Disconnected, () => {
          speakerSourcesRef.current.forEach((n) => {
            try { n.disconnect(); } catch (e) {}
          });
          speakerSourcesRef.current.clear();
          if (micSourceRef.current) {
            try { micSourceRef.current.disconnect(); } catch (e) {}
            micSourceRef.current = null;
          }
          micAnalyserRef.current = null;
          audioElementsRef.current.forEach((el) => {
            try { el.remove(); } catch (e) {}
          });
          audioElementsRef.current.clear();
          if (!disposed) {
            setWebrtcStatus('disconnected');
            const delay = Math.min(10000, 1800 * Math.pow(1.4, rtcAttempt));
            rtcAttempt += 1;
            rtcReconnectRef.current = setTimeout(initLiveKitWebRTC, delay);
          }
        });

        room.on(RoomEvent.MediaDevicesError, (err) => {
          console.warn('[LiveKit Media Device Error]:', err);
          if (!disposed) setWebrtcStatus('mic-error');
        });

        await room.connect(url, token);
        if (disposed) {
          room.disconnect();
          return;
        }
        rtcAttempt = 0;
        await room.localParticipant.setMicrophoneEnabled(true);
        setWebrtcStatus('connected');
      } catch (err) {
        console.debug('LiveKit Cloud WebRTC notice:', err);
        if (!disposed) {
          setWebrtcStatus('disconnected');
          const delay = Math.min(10000, 2000 * Math.pow(1.4, rtcAttempt));
          rtcAttempt += 1;
          rtcReconnectRef.current = setTimeout(initLiveKitWebRTC, delay);
        }
      }
    }

    initWebRtcFnRef.current = initLiveKitWebRTC;
    initLiveKitWebRTC();

    // Real-time audio RMS meter (orb speed reactivity) + sub-150ms local post-AEC barge-in cut-in
    const spkBuf = new Uint8Array(128);
    const micBuf = new Uint8Array(128);
    let lastHotSpkMs = 0;
    const audioMeterId = setInterval(() => {
      if (disposed) return;
      const nowMs = performance.now();
      let spkRms = 0;
      const spkAn = speakerAnalyserRef.current;
      if (spkAn) {
        spkAn.getByteTimeDomainData(spkBuf);
        let sum = 0;
        for (let i = 0; i < spkBuf.length; i++) {
          const v = (spkBuf[i] - 128) / 128;
          sum += v * v;
        }
        spkRms = Math.sqrt(sum / spkBuf.length);
      }
      if (spkRms > 0.015) lastHotSpkMs = nowMs;
      const spkAudible = spkRms > 0.018 || (nowMs - lastHotSpkMs) < 350;
      const normLvl = spkAudible ? Math.min(1, spkRms * 5.2) : 0;
      setOrbAudioLevel((prev) => (Math.abs(prev - normLvl) > 0.05 ? normLvl : prev));

      const micAn = micAnalyserRef.current;
      const isSilent = actionRef.current === 'muted' || actionRef.current === 'standby';
      const agentBusySpeaking = spkAudible || actionRef.current === 'speaking';
      if (micAn && !isSilent && agentBusySpeaking && configRef.current?.audioDucking !== false) {
        micAn.getByteTimeDomainData(micBuf);
        let mSum = 0;
        for (let i = 0; i < micBuf.length; i++) {
          const v = (micBuf[i] - 128) / 128;
          mSum += v * v;
        }
        const micRms = Math.sqrt(mSum / micBuf.length);
        if (micRms >= 0.048) {
          if (!bargeStartRef.current) bargeStartRef.current = nowMs;
          if ((nowMs - bargeStartRef.current) >= 140 && (nowMs - lastBargeSentRef.current) >= 650) {
            lastBargeSentRef.current = nowMs;
            bargeStartRef.current = 0;
            duckedByBargeRef.current = true;
            setSpeakerGainSmooth(0.0, 0.04);
            sendUiAction('barge_in');
          }
        } else {
          bargeStartRef.current = 0;
        }
      } else {
        bargeStartRef.current = 0;
      }
    }, 35);

    return () => {
      disposed = true;
      clearInterval(audioMeterId);
      if (unsubDisplay) unsubDisplay();
      if (unsubTray) unsubTray();
      if (wsReconnect) clearTimeout(wsReconnect);
      if (rtcReconnectRef.current) clearTimeout(rtcReconnectRef.current);
      if (collapseTimerRef.current) clearTimeout(collapseTimerRef.current);
      if (expandFrameRef.current) cancelAnimationFrame(expandFrameRef.current);
      clearOverlayTimers();
      if (wsRef.current) {
        try { wsRef.current.close(); } catch (e) {}
      }
      if (roomRef.current) {
        try { roomRef.current.disconnect(); } catch (e) {}
        roomRef.current = null;
      }
      speakerSourcesRef.current.forEach((n) => {
        try { n.disconnect(); } catch (e) {}
      });
      speakerSourcesRef.current.clear();
      if (micSourceRef.current) {
        try { micSourceRef.current.disconnect(); } catch (e) {}
      }
      if (audioCtxRef.current && audioCtxRef.current.state !== 'closed') {
        try { audioCtxRef.current.close(); } catch (e) {}
      }
      audioElementsRef.current.forEach((el) => {
        try { el.remove(); } catch (e) {}
      });
      audioElementsRef.current.clear();
    };
  }, []);

  const handleSendCommand = (e) => {
    e.preventDefault();
    const txt = commandInput.trim();
    if (!txt) return;
    sendUiAction('user_text', { text: txt });
    setCommandInput('');
  };

  // Derive synced written state beside the Thinking Orb
  let displayLabel = toolLabel;
  if (!displayLabel) {
    if (!bridgeConnected || currentAction === 'connecting' || webrtcStatus === 'connecting') displayLabel = 'Connecting';
    else if (currentAction === 'speaking') displayLabel = 'Speaking';
    else if (currentAction === 'listening') displayLabel = 'Listening';
    else if (currentAction === 'solving' || currentAction === 'thinking') displayLabel = 'Thinking';
    else if (currentAction === 'searching' || currentAction === 'screen') displayLabel = 'Scanning';
    else if (currentAction === 'working' || currentAction === 'open_app') displayLabel = 'Working';
    else if (currentAction === 'muted') displayLabel = 'Privacy Mode';
    else if (currentAction === 'standby') displayLabel = 'Standby';
    else displayLabel = 'Friday';
  }

  const isMutedOrStandby = currentAction === 'muted' || currentAction === 'standby';
  const isBooting = !bridgeConnected || currentAction === 'connecting' || webrtcStatus === 'connecting';
  const showCollapsedText =
    Boolean(toolLabel) ||
    isBooting ||
    (currentAction !== 'breathing' &&
      currentAction !== 'listening' &&
      currentAction !== 'speaking' &&
      !isMutedOrStandby);
  const showHeaderLabel = isCardExpanded || showCollapsedText;
  const requestedOrb = isBooting && !isMutedOrStandby ? 'connecting' : (orbAudioLevel > 0.08 && !isMutedOrStandby ? 'composing' : orbState);
  const safeOrbState = VALID_ORB_STATES.has(requestedOrb) ? requestedOrb : 'breathing';
  const dynamicOrbSpeed = Number((1 + orbAudioLevel * 0.9).toFixed(2));

  useLayoutEffect(() => {
    if (isCardExpanded || renderBody) return;
    const node = notchCenterRef.current;
    if (!node) return;
    const pad = showCollapsedText || isMutedOrStandby || overlayCount > 0 ? 54 : 58;
    const nextW = Math.min(340, Math.max(88, Math.ceil(node.scrollWidth + pad)));
    setPillWidth((prev) => (Math.abs(prev - nextW) > 1 ? nextW : prev));
  }, [displayLabel, showCollapsedText, isMutedOrStandby, overlayCount, isCardExpanded, renderBody]);

  const availW = typeof window !== 'undefined' && window.screen?.availWidth ? window.screen.availWidth - 44 : 636;
  const expandedWidth = Math.min(636, Math.max(320, availW));

  return (
    <div
      id="top-notch-card"
      data-state={currentAction}
      data-morphing={renderBody && !isCardExpanded ? 'closing' : isCardExpanded ? 'expanded' : 'collapsed'}
      className={isCardExpanded ? 'card-expanded' : 'notch-collapsed'}
      style={{ width: `${isCardExpanded ? expandedWidth : pillWidth}px` }}
      onMouseEnter={() => window.livekitBridge?.setMainIgnoreMouse?.(false)}
      onMouseLeave={() => window.livekitBridge?.setMainIgnoreMouse?.(true)}
    >
      {/* 1. COMPACT CENTERED NOTCH PILL: State-Reactive Thinking Orb + Synced Status Text */}
      <div
        className={`notch-header ${isCardExpanded ? 'expanded' : 'collapsed'}`}
        onClick={() => toggleNotchCard()}
      >
        <span className={`header-lead-spacer ${isCardExpanded ? 'open' : ''}`} aria-hidden="true" />
        <div className="notch-center-unit" ref={notchCenterRef}>
          <div className="orb-anchor">
            <div className="orb-scaler">
              <OrbErrorBoundary>
                <ThinkingOrb state={safeOrbState} paused={isMutedOrStandby} size={64} speed={dynamicOrbSpeed} theme="dark" />
              </OrbErrorBoundary>
            </div>
          </div>
          {showHeaderLabel && <span className="status-badge">{displayLabel}</span>}
          {isMutedOrStandby && (
            <button
              type="button"
              className="privacy-unmute-icon-btn"
              aria-label="Unmute Friday"
              onClick={(e) => {
                e.stopPropagation();
                sendUiAction('toggle_mute');
              }}
              title={currentAction === 'standby' ? 'Standby active — click to resume' : 'Privacy Mode active — click to unmute'}
            >
              <Icon name="mic-off" />
            </button>
          )}
          {overlayCount > 0 && (
            <button
              type="button"
              className="overlay-clear-chip"
              onClick={(e) => {
                e.stopPropagation();
                sendUiAction('clear_drawings');
                clearOverlayTimers();
                setOverlayCount(0);
              }}
              title="Clear screen drawings"
            >
              Clear ({overlayCount})
            </button>
          )}
        </div>
        <span className="header-trail-spacer" aria-hidden="true" />

        <button
          type="button"
          className="card-toggle-btn"
          aria-expanded={isCardExpanded}
          aria-label={isCardExpanded ? 'Collapse FRIDAY HUD' : 'Expand FRIDAY HUD'}
          onClick={(e) => {
            e.stopPropagation();
            toggleNotchCard();
          }}
          onKeyDown={(e) => {
            if (e.key === 'Escape' && isCardExpanded) toggleNotchCard(false);
          }}
          title={isCardExpanded ? 'Collapse Notch' : 'Expand Controls'}
        >
          <span className={`chev-rotator ${isCardExpanded ? 'open' : ''}`}>
            <Icon name="chev-down" />
          </span>
        </button>
      </div>

      {/* 2. EXPANDED AGUI CARD BODY (stays mounted during calm collapse dissolve) */}
      {renderBody && (
        <div className={`notch-card-body ${isCardExpanded ? 'entering' : 'closing'}`}>
          <div className="card-nav" role="tablist" aria-label="FRIDAY Sections">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'live'}
              className={`nav-tab ${activeTab === 'live' ? 'active' : ''}`}
              onClick={() => setActiveTab('live')}
            >
              <Icon name="chat" />
              <span>Live Turn</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'sketch'}
              className={`nav-tab ${activeTab === 'sketch' ? 'active' : ''}`}
              onClick={() => setActiveTab('sketch')}
            >
              <Icon name="sketch" />
              <span>Sketch Studio</span>
              {hasUnreadSketch && <span className="tab-unread-dot" />}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'settings'}
              className={`nav-tab ${activeTab === 'settings' ? 'active' : ''}`}
              onClick={() => setActiveTab('settings')}
            >
              <Icon name="settings" />
              <span>Controls</span>
            </button>
          </div>

          <div className="card-content-area">
            {activeTab === 'live' && (
              <div className="live-turn-view">
                <div className="transcript-box">
                  <div className="box-header-row">
                    <span className="box-title">Friday Ambient Feed</span>
                    <div className="box-header-right">
                      {feed.length > 0 && (
                        <button
                          type="button"
                          className="feed-clear-btn"
                          onClick={() => setFeed([])}
                        >
                          Clear
                        </button>
                      )}
                      <span className={`bridge-dot ${bridgeConnected ? 'online' : 'offline'}`}>
                        {bridgeConnected ? '● Bridge Connected' : '○ Reconnecting...'}
                      </span>
                    </div>
                  </div>
                  {feed.length > 0 && (currentAction === 'muted' || currentAction === 'standby') && (
                    <div className="feed-status-strip">{transcript}</div>
                  )}
                  {feed.length === 0 ? (
                    <p className="transcript-text muted-copy">{transcript}</p>
                  ) : (
                    <div className="conversation-feed">
                      {feed.map((entry) => (
                        <div key={entry.id} className={`feed-item ${entry.role}`}>
                          <div className="feed-role-row">
                            <span className="feed-role">
                              {entry.role === 'user' ? 'RISHI' : 'FRIDAY'}
                            </span>
                            {entry.ts && <span className="feed-ts">{entry.ts}</span>}
                          </div>
                          <span className="feed-msg">{entry.text}</span>
                        </div>
                      ))}
                      <div ref={feedEndRef} />
                    </div>
                  )}
                </div>

                <form className="command-input-form" onSubmit={handleSendCommand}>
                  <input
                    type="text"
                    className="command-input-field"
                    value={commandInput}
                    onChange={(e) => setCommandInput(e.target.value)}
                    placeholder="Type a silent command for FRIDAY..."
                    aria-label="Send text command to FRIDAY"
                  />
                  <button type="submit" className="command-send-btn">
                    Send
                  </button>
                </form>

                <div className="quick-action-row">
                  <button
                    type="button"
                    className="action-pill"
                    onClick={() => sendUiAction('inspect_screen')}
                  >
                    <Icon name="scan" />
                    <span>Inspect Screen</span>
                  </button>
                  <button
                    type="button"
                    className="action-pill"
                    onClick={() => {
                      sendUiAction('clear_drawings');
                      clearOverlayTimers();
                      setOverlayCount(0);
                    }}
                  >
                    <Icon name="erase" />
                    <span>Clear Overlay</span>
                  </button>
                  <button
                    type="button"
                    className={`action-pill ${currentAction === 'muted' ? 'danger' : ''}`}
                    onClick={() => sendUiAction('toggle_mute')}
                  >
                    <Icon name={currentAction === 'muted' ? 'mic' : 'mic-off'} />
                    <span>{currentAction === 'muted' ? 'Unmute Friday' : 'Privacy Mute'}</span>
                  </button>
                  <button
                    type="button"
                    className="action-pill"
                    onClick={() => sendUiAction('glide_cursor')}
                  >
                    <Icon name="cursor" />
                    <span>Glide Test</span>
                  </button>
                </div>
              </div>
            )}

            {activeTab === 'sketch' && (
              <FridaySketchCanvas
                customCode={liveSketch?.code}
                customTitle={liveSketch?.title}
                onProjectToScreen={(code, title) =>
                  sendUiAction('project_sketch', { code, label: title, duration: 20 })
                }
              />
            )}

            {activeTab === 'settings' && (
              <ControlPanel
                config={config}
                onUpdateConfig={handleUpdateConfig}
                bridgeConnected={bridgeConnected}
                webrtcStatus={webrtcStatus}
                telemetry={{ dpr: dprValue }}
                onReconnectRtc={() => initWebRtcFnRef.current?.()}
                onTriggerAction={(act) => sendUiAction(act)}
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export function App() {
  return (
    <RootErrorBoundary>
      <FridayHudApp />
    </RootErrorBoundary>
  );
}
