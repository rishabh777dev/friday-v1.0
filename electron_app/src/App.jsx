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
            }
          } catch (err) {}
        };
        ws.onclose = () => {
          wsReconnect = setTimeout(connectLocalBridge, 1200);
        };
      } catch (e) {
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
                audioElement.volume = 1.0;
                audioElement.autoplay = true;
                document.body.appendChild(audioElement);
                audioElement.play().catch(() => {});
              }
            });

            // When Active Speakers change (User vs Agent speaking)
            room.on(RoomEvent.ActiveSpeakersChanged, (speakers) => {
              const agentSpeaking = speakers.some(s => s.isAgent || s.identity.includes('agent'));
              const userSpeaking = speakers.some(s => !s.isAgent && s.identity === 'rishi-user');

              if (agentSpeaking) {
                setCurrentAction('speaking');
                setOrbState('composing');
              } else if (userSpeaking) {
                setCurrentAction('listening');
                setOrbState('listening');
              } else {
                // Only reset to idle if we were speaking or listening (do not override active tools/thinking)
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

  const isExpanded = currentAction === 'speaking' || currentAction === 'working' || currentAction === 'searching' || currentAction === 'solving';

  let displayLabel = toolLabel;
  if (!displayLabel) {
    if (currentAction === 'speaking') displayLabel = 'Speaking....';
    else if (currentAction === 'solving') displayLabel = 'Thinking....';
    else if (currentAction === 'searching') displayLabel = 'Searching....';
    else if (currentAction === 'working') displayLabel = 'Working....';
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
        <ThinkingOrb key={orbState} state={orbState} size={64} theme="dark" />
      </div>
      {isExpanded && <div className="status-label">{displayLabel}</div>}
    </div>
  );
}
