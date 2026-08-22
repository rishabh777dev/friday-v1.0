import React, { useState, useEffect } from 'react';
import './Dashboard.css';

const Dashboard = ({ onClose }) => {
  const [activeTab, setActiveTab] = useState('overview');
  const [telemetry, setTelemetry] = useState({
    cpu: 0,
    ram: 0,
    disk: 0,
    battery: 100,
    processes: [],
    logs: [],
    status: 'OPERATIONAL'
  });

  useEffect(() => {
    const ws = new WebSocket('ws://127.0.0.1:8765');
    
    ws.onopen = () => {
      console.log('Connected to FRIDAY telemetry stream');
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        setTelemetry(prev => ({ ...prev, ...data }));
      } catch (e) {
        console.error('Error parsing telemetry data', e);
      }
    };

    ws.onerror = (error) => {
      console.error('WebSocket Error:', error);
    };

    return () => {
      ws.close();
    };
  }, []);

  const renderOverviewTab = () => (
    <div className="tab-content overview-tab">
      <div className="telemetry-grid">
        <div className="gauge-card">
          <div className="gauge-title">CPU</div>
          <div className="gauge-value cyan-glow">{telemetry.cpu}%</div>
          <div className="progress-bar"><div className="progress-fill cyan-bg" style={{ width: `${telemetry.cpu}%` }}></div></div>
        </div>
        <div className="gauge-card">
          <div className="gauge-title">RAM</div>
          <div className="gauge-value amber-glow">{telemetry.ram}%</div>
          <div className="progress-bar"><div className="progress-fill amber-bg" style={{ width: `${telemetry.ram}%` }}></div></div>
        </div>
        <div className="gauge-card">
          <div className="gauge-title">DISK</div>
          <div className="gauge-value emerald-glow">{telemetry.disk}%</div>
          <div className="progress-bar"><div className="progress-fill emerald-bg" style={{ width: `${telemetry.disk}%` }}></div></div>
        </div>
        <div className="gauge-card">
          <div className="gauge-title">BATTERY</div>
          <div className="gauge-value crimson-glow">{telemetry.battery}%</div>
          <div className="progress-bar"><div className="progress-fill crimson-bg" style={{ width: `${telemetry.battery}%` }}></div></div>
        </div>
      </div>

      <div className="section-title">Active Processes</div>
      <div className="table-container">
        <table className="data-table">
          <thead>
            <tr>
              <th>PID</th>
              <th>Name</th>
              <th>RAM (MB)</th>
            </tr>
          </thead>
          <tbody>
            {telemetry.processes.length > 0 ? (
              telemetry.processes.map(p => (
                <tr key={p.pid}>
                  <td>{p.pid}</td>
                  <td>{p.name}</td>
                  <td>{p.ram}</td>
                </tr>
              ))
            ) : (
              <tr><td colSpan="3" className="empty-state">No active processes data</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="quick-actions">
        <button className="action-btn">Run Diagnostics</button>
        <button className="action-btn">Optimize Memory</button>
        <button className="action-btn">Clear Cache</button>
      </div>
    </div>
  );

  const renderMemoryTab = () => (
    <div className="tab-content memory-tab">
      <div className="profile-card">
        <div className="profile-header">USER PROFILE SUMMARY</div>
        <div className="profile-details">
          <div className="detail-item"><span className="label">User:</span> Rishi / Sir</div>
          <div className="detail-item"><span className="label">Timezone:</span> IST</div>
          <div className="detail-item"><span className="label">Persona:</span> FRIDAY</div>
        </div>
      </div>

      <div className="section-title">Learned Lessons</div>
      <div className="table-container">
        <table className="data-table">
          <thead>
            <tr>
              <th>Domain</th>
              <th>Problem</th>
              <th>Solution</th>
              <th>Success Count</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>System</td>
              <td>High Memory Usage</td>
              <td>Clear temp caches</td>
              <td>12</td>
            </tr>
            <tr>
              <td>Coding</td>
              <td>Python Path Issues</td>
              <td>Use absolute paths in venv</td>
              <td>5</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  );

  const renderMcpTab = () => (
    <div className="tab-content mcp-tab">
      <div className="server-cards">
        <div className="server-card connected">
          <div className="server-header">
            <span className="server-name">android_phone</span>
            <span className="status-indicator">● Connected</span>
          </div>
          <div className="tool-list">
            <div className="tool-item">
              <div className="tool-name">get_battery_level</div>
              <div className="tool-params">Params: none</div>
            </div>
            <div className="tool-item">
              <div className="tool-name">send_sms</div>
              <div className="tool-params">Params: to, message</div>
            </div>
          </div>
        </div>
        
        <div className="server-card connected">
          <div className="server-header">
            <span className="server-name">windows_system</span>
            <span className="status-indicator">● Connected</span>
          </div>
          <div className="tool-list">
            <div className="tool-item">
              <div className="tool-name">execute_powershell</div>
              <div className="tool-params">Params: command</div>
            </div>
          </div>
        </div>

        <div className="server-card disconnected">
          <div className="server-header">
            <span className="server-name">filesystem</span>
            <span className="status-indicator disconnected">● Disconnected</span>
          </div>
          <div className="tool-list">
            <div className="tool-item">
              <div className="tool-name">read_file</div>
              <div className="tool-params">Params: path</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );

  const renderAgentsTab = () => (
    <div className="tab-content agents-tab">
      <div className="section-title">Specialist Sub-agents</div>
      <div className="agent-cards">
        <div className="agent-card">
          <div className="agent-icon cyan-bg">R</div>
          <div className="agent-info">
            <div className="agent-name">Research Agent</div>
            <div className="agent-status">Standby</div>
          </div>
        </div>
        <div className="agent-card">
          <div className="agent-icon amber-bg">S</div>
          <div className="agent-info">
            <div className="agent-name">SysAdmin Agent</div>
            <div className="agent-status pulse-text">Active</div>
          </div>
        </div>
        <div className="agent-card">
          <div className="agent-icon emerald-bg">C</div>
          <div className="agent-info">
            <div className="agent-name">Code Agent</div>
            <div className="agent-status">Standby</div>
          </div>
        </div>
      </div>

      <div className="section-title mt-4">Active Background Tasks</div>
      <div className="tasks-list">
        <div className="task-item">
          <div className="task-desc">Monitor system logs</div>
          <div className="task-badge running">Running</div>
        </div>
        <div className="task-item">
          <div className="task-desc">Sync GitHub repos</div>
          <div className="task-badge completed">Completed</div>
        </div>
        <div className="task-item">
          <div className="task-desc">Connect to test DB</div>
          <div className="task-badge failed">Failed</div>
        </div>
      </div>
    </div>
  );

  const renderDiagnosticsTab = () => (
    <div className="tab-content diagnostics-tab">
      <div className="health-status">
        SYSTEM STATUS: <span className={`status-text ${telemetry.status === 'OPERATIONAL' ? 'emerald-glow' : 'crimson-glow'}`}>{telemetry.status}</span>
      </div>
      
      <div className="section-title">Real-time Tool Execution Logs</div>
      <div className="logs-container">
        {telemetry.logs.length > 0 ? (
          telemetry.logs.map((log, idx) => (
            <div key={idx} className="log-entry">
              <span className="log-time">[{log.timestamp}]</span>
              <span className={`log-icon ${log.status === 'success' ? 'emerald-text' : 'crimson-text'}`}>
                {log.status === 'success' ? '✓' : '✗'}
              </span>
              <span className="log-tool">{log.tool}</span>
              <span className="log-latency">{log.latency}ms</span>
            </div>
          ))
        ) : (
          <div className="log-entry empty">Waiting for telemetry logs...</div>
        )}
      </div>
    </div>
  );

  return (
    <div className="dashboard-container">
      <div className="dashboard-header">
        <div className="header-left">
          <div className="friday-badge">FRIDAY</div>
          <div className="header-title">MISSION CONTROL</div>
        </div>
        <button className="close-btn" onClick={onClose}>×</button>
      </div>

      <div className="dashboard-nav">
        {['overview', 'memory', 'mcp', 'agents', 'diagnostics'].map(tab => (
          <button 
            key={tab}
            className={`nav-btn ${activeTab === tab ? 'active' : ''}`}
            onClick={() => setActiveTab(tab)}
          >
            {tab.toUpperCase()}
          </button>
        ))}
      </div>

      <div className="dashboard-body">
        {activeTab === 'overview' && renderOverviewTab()}
        {activeTab === 'memory' && renderMemoryTab()}
        {activeTab === 'mcp' && renderMcpTab()}
        {activeTab === 'agents' && renderAgentsTab()}
        {activeTab === 'diagnostics' && renderDiagnosticsTab()}
      </div>
    </div>
  );
};

export { Dashboard };
export default Dashboard;
