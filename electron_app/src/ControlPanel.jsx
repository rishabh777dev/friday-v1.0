import React from 'react';

const WRITING_STYLES = [
  { id: 'concise', label: 'Concise' },
  { id: 'technical', label: 'Technical' },
  { id: 'professional', label: 'Executive' },
  { id: 'casual', label: 'Casual' },
];

const VOICE_OPTIONS = [
  { id: 'Aoede', label: 'Aoede' },
  { id: 'Puck', label: 'Puck' },
  { id: 'Charon', label: 'Charon' },
  { id: 'Kore', label: 'Kore' },
  { id: 'Fenrir', label: 'Fenrir' },
];

export function ControlPanel({
  config,
  onUpdateConfig,
  bridgeConnected,
  webrtcStatus,
  telemetry,
  onReconnectRtc,
  onTriggerAction,
}) {
  const update = (key, value) => {
    onUpdateConfig({ ...config, [key]: value });
  };

  const rtcLabel =
    webrtcStatus === 'connected'
      ? 'Ready'
      : webrtcStatus === 'connecting' || webrtcStatus === 'reconnecting'
      ? 'Linking'
      : 'Offline';

  return (
    <div className="control-panel-wrapper">
      <div className="settings-header">
        <div>
          <h3>Friday AGUI Controls</h3>
          <p className="settings-subtitle">Real-time cursor kinematics, voice persona & telemetry</p>
        </div>
        <div className="telemetry-pills">
          <span className={`tele-pill ${bridgeConnected ? 'ok' : 'warn'}`}>
            WS {bridgeConnected ? 'Live' : 'Retry'}
          </span>
          <button
            type="button"
            className={`tele-pill ${webrtcStatus === 'connected' ? 'ok' : 'warn'} tele-pill-btn`}
            onClick={() => onReconnectRtc?.()}
            title="Reconnect LiveKit Audio"
          >
            RTC {rtcLabel}
          </button>
          <span className="tele-pill neutral">
            DPI {Number(telemetry?.dpr || window.devicePixelRatio || 1).toFixed(1)}x
          </span>
        </div>
      </div>

      <div className="settings-grid">
        {/* Smooth Cursor Speed */}
        <div className="setting-card">
          <div className="setting-info">
            <span className="setting-title">Smooth Cursor Glide</span>
            <span className="setting-desc">Cubic-bezier glide duration: <b>{config.cursorGlideSpeed}ms</b></span>
          </div>
          <input
            type="range"
            aria-label="Smooth Cursor Glide duration in milliseconds"
            min="250"
            max="1200"
            step="50"
            value={config.cursorGlideSpeed}
            onChange={(e) => update('cursorGlideSpeed', Number(e.target.value))}
            className="speed-range"
          />
        </div>

        {/* Persistent Text Injector */}
        <div className="setting-card">
          <div className="setting-info">
            <span className="setting-title">Zero-Clobber Text Injector</span>
            <span className="setting-desc">Direct Win32 Unicode SendInput (fallback clipboard paste)</span>
          </div>
          <label className="switch">
            <input
              type="checkbox"
              aria-label="Toggle Zero-Clobber Direct Text Injector"
              checked={Boolean(config.persistentInjector)}
              onChange={(e) => update('persistentInjector', e.target.checked)}
            />
            <span className="slider round"></span>
          </label>
        </div>

        {/* Response Writing Style (custom segmented pills — no native popup leaving card bounds) */}
        <div className="setting-card setting-card-col">
          <div className="setting-info">
            <span className="setting-title">Response Tone & Context</span>
            <span className="setting-desc">Steers FRIDAY's live response style & technical depth</span>
          </div>
          <div className="segmented-group" role="group" aria-label="Response style">
            {WRITING_STYLES.map((st) => (
              <button
                key={st.id}
                type="button"
                className={`seg-btn ${(config.writingContext || 'concise') === st.id ? 'active' : ''}`}
                onClick={() => update('writingContext', st.id)}
              >
                {st.label}
              </button>
            ))}
          </div>
        </div>

        {/* Voice Persona Selection */}
        <div className="setting-card setting-card-col">
          <div className="setting-info">
            <span className="setting-title">Agent Voice Persona</span>
            <span className="setting-desc">Gemini Live voice (applied live or on session reconnect)</span>
          </div>
          <div className="segmented-group" role="group" aria-label="Agent Voice Persona">
            {VOICE_OPTIONS.map((v) => (
              <button
                key={v.id}
                type="button"
                className={`seg-btn ${(config.selectedVoice || 'Aoede') === v.id ? 'active' : ''}`}
                onClick={() => update('selectedVoice', v.id)}
              >
                {v.label}
              </button>
            ))}
          </div>
        </div>

        {/* Audio Ducking */}
        <div className="setting-card">
          <div className="setting-info">
            <span className="setting-title">Session Ducking Preference</span>
            <span className="setting-desc">Signals background audio restraint during voice turns</span>
          </div>
          <label className="switch">
            <input
              type="checkbox"
              aria-label="Toggle Session Audio Ducking Preference"
              checked={Boolean(config.audioDucking)}
              onChange={(e) => update('audioDucking', e.target.checked)}
            />
            <span className="slider round"></span>
          </label>
        </div>

        {/* HUD Diagnostics */}
        <div className="setting-card">
          <div className="setting-info">
            <span className="setting-title">Overlay & Window Controls</span>
            <span className="setting-desc">Verify ClickyDraw transparent layer or quit desktop HUD</span>
          </div>
          <div className="diag-btn-row">
            <button
              type="button"
              className="seg-btn"
              onClick={() => onTriggerAction?.('test_bubble')}
            >
              Test Overlay
            </button>
            <button
              type="button"
              className="seg-btn danger-btn"
              onClick={() => window.livekitBridge?.quitApp?.()}
            >
              Quit HUD
            </button>
          </div>
        </div>

        {/* Real Active Shortcuts */}
        <div className="hotkey-banner">
          <span>
            <b>Shortcuts:</b> <code>Ctrl + Shift + Space</code> Privacy Mute &nbsp;&bull;&nbsp; <code>Ctrl + Shift + D</code> Show / Hide HUD
          </span>
        </div>
      </div>
    </div>
  );
}
