import React, { useState, useEffect, useRef } from 'react';
import { Room, RoomEvent, Track } from 'livekit-client';
import { ThinkingOrb } from 'thinking-orbs';
import './App.css';

export function App() {
  const [currentAction, setCurrentAction] = useState('idle'); // 'idle' | 'listening' | 'speaking' | 'working' | 'searching' | 'solving'
  const [orbState, setOrbState] = useState('breathing');
  const [toolLabel, setToolLabel] = useState('');
  const roomRef = useRef(null);
  const actionRef = useRef('idle');
  const isWsConnectedRef = useRef(false);
  const audioElementRef = useRef(null);

  // Keep actionRef in sync to prevent WebRTC speaker race conditions
  useEffect(() => {
    actionRef.current = currentAction;
  }, [currentAction]);

  useEffect(() => {
    let ws = null;
    let wsReconnect = null;

    // 1. Connect to Local Friday Bridge for High-Speed Tool & Real-Time State Events
    function connectLocalBridge() {
      try {
        ws = new WebSocket('ws://127.0.0.1:8765');
        ws.onopen = () => {
          isWsConnectedRef.current = true;
          console.log('[Friday Bridge]: Connected to authoritative backend bridge');
        };
        ws.onmessage = (event) => {
          try {
            const data = JSON.parse(event.data);
            if (data.type === 'state') {
              const rawState = (data.state || 'breathing').toLowerCase();
              const tool = data.tool || '';

              console.log('[Friday Bridge State]:', rawState, tool);

              setToolLabel(tool);
              setCurrentAction(rawState);

              if (rawState === 'listening') {
                setOrbState('listening');
              } else if (rawState === 'speaking') {
                setOrbState('composing');
              } else if (rawState === 'solving' || rawState === 'thinking') {
                setOrbState('solving');
              } else if (rawState === 'searching' || rawState === 'screen') {
                setOrbState('searching');
              } else if (rawState === 'working' || rawState === 'open_app') {
                setOrbState('working');
              } else {
                setOrbState('breathing');
              }

              // Hardware defense: If muted or standby, immediately kill any playing audio
              if (rawState === 'muted' || rawState === 'standby') {
                if (audioElementRef.current) {
                  try {
                    audioElementRef.current.pause();
                    audioElementRef.current.currentTime = 0;
                  } catch (e) {}
                }
              }
            }
          } catch (err) {}
        };
        ws.onclose = () => {
          isWsConnectedRef.current = false;
          wsReconnect = setTimeout(connectLocalBridge, 1200);
        };
      } catch (e) {
        isWsConnectedRef.current = false;
        wsReconnect = setTimeout(connectLocalBridge, 1200);
      }
    }

    connectLocalBridge();

    // 2. Connect to LiveKit Cloud via WebRTC
    async function initLiveKitWebRTC() {
      if (window.livekitBridge && window.livekitBridge.getToken) {
        try {
          const { token, url } = await window.livekitBridge.getToken('friday-room', 'rishi-user');
          if (token && url) {
            const room = new Room({
              adaptiveStream: true,
              dynacast: true,
            });
            roomRef.current = room;

            // When Agent publishes Audio Track -> Attach & Play through Speakers!
            room.on(RoomEvent.TrackSubscribed, (track, publication, participant) => {
              if (track.kind === Track.Kind.Audio) {
                const audioElement = track.attach();
                audioElementRef.current = audioElement;
                audioElement.volume = 1.0;
                audioElement.autoplay = true;
                document.body.appendChild(audioElement);

                // Hardware-level audio synchronization with speaker playout:
                audioElement.onplay = () => {
                  setCurrentAction('speaking');
                  setOrbState('composing');
                };
                audioElement.onended = () => {
                  setCurrentAction('idle');
                  setOrbState('breathing');
                };
                audioElement.onpause = () => {
                  if (actionRef.current === 'speaking') {
                    setCurrentAction('idle');
                    setOrbState('breathing');
                  }
                };

                audioElement.play().catch(() => {});
              }
            });

            // When Active Speakers change (Fallback if local WebSocket bridge is offline)
            room.on(RoomEvent.ActiveSpeakersChanged, (speakers) => {
              if (isWsConnectedRef.current) {
                // Authoritative state already supplied via local WebSocket from Python backend
                return;
              }

              const agentSpeaking = speakers.some(s => s.isAgent || s.identity.includes('agent'));
              const userSpeaking = speakers.some(s => !s.isAgent && s.identity === 'rishi-user');

              if (agentSpeaking) {
                setCurrentAction('speaking');
                setOrbState('composing');
              } else if (userSpeaking && actionRef.current !== 'speaking') {
                setCurrentAction('listening');
                setOrbState('listening');
              } else {
                if (actionRef.current === 'speaking' || actionRef.current === 'listening') {
                  setCurrentAction('idle');
                  setOrbState('breathing');
                }
              }
            });

            await room.connect(url, token);
            await room.localParticipant.enableMicrophone();
          }
        } catch (err) {
          console.debug('LiveKit Cloud WebRTC notice:', err);
        }
      }
    }

    initLiveKitWebRTC();

    return () => {
      if (ws) ws.close();
      if (wsReconnect) clearTimeout(wsReconnect);
      if (roomRef.current) roomRef.current.disconnect();
    };
  }, []);

  const isExpanded = currentAction !== 'idle' && currentAction !== 'breathing';

  let displayLabel = toolLabel;
  if (!displayLabel) {
    if (currentAction === 'speaking') displayLabel = 'Speaking....';
    else if (currentAction === 'listening') displayLabel = 'Listening....';
    else if (currentAction === 'solving') displayLabel = 'Thinking....';
    else if (currentAction === 'searching') displayLabel = 'Searching....';
    else if (currentAction === 'working') displayLabel = 'Working....';
    else if (currentAction === 'muted') displayLabel = 'Privacy Mode';
    else if (currentAction === 'standby') displayLabel = 'Standing by';
    else displayLabel = 'Friday';
  } else {
    // Format tool labels cleanly e.g. "Opening Spotify...."
    if (!displayLabel.endsWith('....') && !displayLabel.endsWith('...')) {
      displayLabel = displayLabel.charAt(0).toUpperCase() + displayLabel.slice(1).toLowerCase() + '....';
    }
  }

  return (
    <div id="island-container" className={isExpanded ? 'expanded' : 'collapsed'}>
      <div className="orb-wrapper">
        <ThinkingOrb state={orbState} size={64} theme="dark" />
      </div>
      {isExpanded && <div className="status-label">{displayLabel}</div>}
    </div>
  );
}
