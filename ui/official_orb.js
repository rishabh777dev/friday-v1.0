import { resolvePreset, MODE_DRAWS, STATE_TO_MODE } from 'thinking-orbs/engine';

export class OfficialThinkingOrb {
  constructor(canvasElement, state = 'breathing', size = 64, isDark = true) {
    this.canvas = typeof canvasElement === 'string' ? document.getElementById(canvasElement) : canvasElement;
    this.ctx = this.canvas.getContext('2d');
    this.state = state;
    this.size = size;
    this.isDark = isDark;
    this.speed = 1.0;
    this.running = true;
    
    // Scale for Retina / High-DPI screens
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

  setTheme(isDark) {
    this.isDark = isDark;
  }

  _startLoop() {
    const render = () => {
      if (this.running) {
        this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
        this.ctx.clearRect(0, 0, this.size, this.size);
        
        const w = this.resolved.speed * this.speed;
        const timeSec = (performance.now() / 1000.0) * w;
        
        if (this.drawFn) {
          this.drawFn(this.ctx, this.size, timeSec, this.isDark, this.resolved.opts);
        }
      }
      requestAnimationFrame(render);
    };
    requestAnimationFrame(render);
  }
}

if (typeof window !== 'undefined') {
  window.OfficialThinkingOrb = OfficialThinkingOrb;
  window.ThinkingOrb = OfficialThinkingOrb;
}
