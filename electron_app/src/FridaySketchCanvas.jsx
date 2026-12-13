import React, { useEffect, useRef, useState } from 'react';

export function extractClickyChips(rawCode) {
  const chips = [];
  const src = String(rawCode || '');
  const re = /\bchip\s*\(\s*(['"`])((?:\\.|(?!\1).)+)\1\s*\)/g;
  let m;
  while ((m = re.exec(src)) !== null) {
    const val = m[2].replace(/\\(['"`\\])/g, '$1').trim();
    if (val && !chips.includes(val)) chips.push(val);
  }
  return chips;
}

export function buildClickyFragment(rawCode) {
  let body = String(rawCode || '').trim();
  // Strip markdown code fences if the model wrapped its ClickyDraw snippet in ```js / ```
  body = body.replace(/^```[\w-]*\s*\r?\n?/, '').replace(/\r?\n?```\s*$/, '').trim();
  body = body.replace(/sketch\s*\(\s*(['"`])([\s\S]*?)\1\s*\)\s*;?/gi, '$2');
  return body.replace(/\{([^}]*)\}/g, (_match, inner) => {
    if (!/(?:color\s*:|fill\s*:\s*true)/i.test(inner)) {
      return `{${inner}}`;
    }
    let out = inner;
    const colMatch = inner.match(/color\s*:\s*(['"][^'"]+['"])/i);
    const colVal = colMatch ? colMatch[1] : null;
    if (colVal) {
      out = out.replace(/color\s*:\s*['"][^'"]+['"]/gi, `tone: ${colVal}`);
    }
    if (/fill\s*:\s*true/i.test(out)) {
      out = out.replace(/fill\s*:\s*true/gi, `fill: ${colVal || "'butter'"}`);
    }
    return `{${out}}`;
  });
}

// ClickyDraw v1.6 compatibility preamble so both official primitives (rect, text, arrow([[a],[b]]))
// AND higher-level helpers (box, 2-arg/4-num arrow & line, string color shorthands, chip) run cleanly.
export function buildClickyProgram(rawCode) {
  const body = buildClickyFragment(rawCode);

  const preamble = `
var __activeTone = null;
var __nums = function(s) {
  if (typeof s !== 'string') return null;
  var m = s.match(/-?\\d+(?:\\.\\d+)?/g);
  return m ? m.map(Number) : null;
};
var __normOpts = function(o, fallbackTone) {
  var res = (typeof o === 'string') ? { tone: o } : (o ? Object.assign({}, o) : {});
  if ((res.color || res.stroke) && !res.tone) {
    res.tone = res.color || res.stroke;
    delete res.color;
  }
  if (!res.tone) {
    if (fallbackTone) res.tone = fallbackTone;
    else if (__activeTone) res.tone = __activeTone;
  }
  return res;
};
var color = function(c) {
  __activeTone = (typeof c === 'string' && c.trim()) ? c.trim() : null;
};
var pen = color;
var chip = function() {};
var followup = function() {};
var __origText = text;
text = (function(orig) {
  return function(x, y, s, o) {
    if (typeof x === 'string') {
      var ns = __nums(x);
      if (ns && ns.length >= 2) return orig(ns[0], ns[1], String(y || ''), __normOpts(s));
    }
    return orig(x, y, s, __normOpts(o));
  };
})(__origText);
var __origArrow = arrow;
arrow = (function(orig) {
  return function(a, b, c, d, e) {
    if (typeof a === 'string') {
      var ns = __nums(a);
      if (ns && ns.length >= 4) return orig([[ns[0], ns[1]], [ns[2], ns[3]]], __normOpts(b));
    }
    if (typeof a === 'number' && typeof b === 'number' && typeof c === 'number' && typeof d === 'number') {
      return orig([[a, b], [c, d]], __normOpts(e));
    }
    if (Array.isArray(a) && Array.isArray(b) && typeof b[0] === 'number') {
      return orig([a, b], __normOpts(c));
    }
    return orig(a, __normOpts(b));
  };
})(__origArrow);
var __origLine = line;
line = (function(orig) {
  return function(a, b, c, d, e) {
    if (typeof a === 'string') {
      var ns = __nums(a);
      if (ns && ns.length >= 4) return orig([[ns[0], ns[1]], [ns[2], ns[3]]], __normOpts(b));
    }
    if (typeof a === 'number' && typeof b === 'number' && typeof c === 'number' && typeof d === 'number') {
      return orig([[a, b], [c, d]], __normOpts(e));
    }
    if (Array.isArray(a) && Array.isArray(b) && typeof b[0] === 'number') {
      return orig([a, b], __normOpts(c));
    }
    return orig(a, __normOpts(b));
  };
})(__origLine);
var __origCircle = circle;
circle = (function(orig) {
  return function(x, y, r, o) {
    if (typeof x === 'string') {
      var ns = __nums(x);
      if (ns && ns.length >= 2) {
        o = y;
        x = ns[0];
        y = ns[1];
        r = ns.length >= 3 ? ns[2] : 40;
      }
    }
    o = __normOpts(o);
    var res = orig(x, y, r, o);
    var isDark = (o.fill === 'ink');
    if (o.label) {
      var ty = o.sub ? (y - 4) : (y + 5);
      text(x, ty, String(o.label), { anchor: 'middle', size: 14, weight: 600, tone: isDark ? '#F4F4F5' : 'ink' });
    }
    if (o.sub) {
      text(x, y + 14, String(o.sub), { anchor: 'middle', size: 11, tone: isDark ? '#CBD5E1' : '#374151' });
    }
    return res;
  };
})(__origCircle);
var __origEllipse = ellipse;
ellipse = (function(orig) {
  return function(x, y, rx, ry, o) {
    if (typeof x === 'string') {
      var ns = __nums(x);
      if (ns && ns.length >= 4) return orig(ns[0], ns[1], ns[2], ns[3], __normOpts(y));
    }
    return orig(x, y, rx, ry, __normOpts(o));
  };
})(__origEllipse);
var __origRect = rect;
rect = (function(orig) {
  return function(x, y, w, h, o) {
    if (typeof x === 'string') {
      var ns = __nums(x);
      if (ns && ns.length >= 4) return orig(ns[0], ns[1], ns[2], ns[3], __normOpts(y));
    }
    return orig(x, y, w, h, __normOpts(o));
  };
})(__origRect);
var box = function(x, y, w, h, o) {
  if (typeof x === 'string') {
    var ns = __nums(x);
    if (ns && ns.length >= 4) {
      o = y;
      x = ns[0];
      y = ns[1];
      w = ns[2];
      h = ns[3];
    }
  }
  o = __normOpts(o);
  var explicitNoFill = (o.fill === false || o.fill === 'none' || o.fill === 'transparent');
  var isLargeContainer = (Number(w) >= 340 || Number(h) >= 210) && !o.fill;
  var hasTextOrFill = Boolean(o.fill || o.label || o.sub || (o.tone && o.tone !== 'ink'));
  var fillTone = (explicitNoFill || isLargeContainer || !hasTextOrFill)
    ? null
    : (o.fill || (o.tone && o.tone !== 'ink' ? o.tone : 'butter'));
  var strokeTone = o.stroke || (fillTone ? (o.tone || 'ink') : (o.tone || 'ink'));
  var isDark = (fillTone === 'ink');
  var rectOpts = { tone: strokeTone, r: o.r != null ? o.r : 10, wash: false };
  if (fillTone) {
    rectOpts.fill = fillTone;
    rectOpts.fillAlpha = o.fillAlpha != null ? o.fillAlpha : 0.9;
  }
  rect(x, y, w, h, rectOpts);
  if (o.label) {
    var ty = o.sub ? (y + h * 0.42) : (y + h * 0.56);
    text(x + w / 2, ty, String(o.label), { anchor: 'middle', size: 15, weight: 600, tone: isDark ? '#F4F4F5' : 'ink' });
  }
  if (o.sub) {
    text(x + w / 2, y + h * 0.72, String(o.sub), { anchor: 'middle', size: 12, tone: isDark ? '#CBD5E1' : '#374151' });
  }
};
var square = function(x, y, s, o) { return box(x, y, s, s, o); };
`;
  return preamble + '\n' + body;
}

const PRESET_SKETCHES = {
  architecture: `
    box(30, 22, 175, 58, { fill: 'butter', label: '1. User Voice Input', sub: 'WebRTC 48kHz Capture' });
    arrow([118, 82], [118, 122], { tone: 'sky', label: 'Audio' });
    box(30, 124, 175, 58, { fill: 'sky', label: '2. Gemini Live Brain', sub: 'Thinking Orb Core' });
    arrow([208, 153], [268, 153], { tone: 'lilac', label: 'Tools' });
    box(270, 124, 195, 58, { fill: 'mint', label: '3. Unified Execution', sub: 'UIA + Vision + MCP' });
    arrow([367, 184], [367, 222], { tone: 'coral', label: 'Render' });
    box(245, 224, 245, 58, { fill: 'peach', label: '4. ClickyDraw Canvas', sub: 'Transparent Full-Screen HUD' });
  `,
  neural: `
    box(35, 14, 470, 44, { fill: 'lilac', label: 'Attention & Latency Convergence', sub: 'Real-time Voice + UIA Grounding' });
    const g = graph(65, 82, 415, 190, { x: [0, 4], y: [0, 100], ticks: true, grid: true, xLabel: 'Turns', yLabel: 'Score %' });
    g.plot([[0, 68], [1, 82], [2, 91], [3, 96], [4, 98]], { tone: 'sky', size: 3.5, label: 'Accuracy' });
    g.plot([[0, 58], [1, 42], [2, 28], [3, 18], [4, 14]], { tone: 'coral', size: 3, dash: [6, 4], label: 'Latency' });
  `,
  cursor: `
    box(45, 22, 445, 50, { fill: 'mint', label: 'Smooth Gliding Pen Protocol', sub: 'Physical DPI -> Logical DIP Transform' });
    arrow([95, 76], [240, 185], { tone: 'sky', width: 3, label: 'Sequential Stroke' });
    circle(255, 200, 22, { fill: 'sun', tone: 'ink' });
    text(255, 205, 'Hit', { anchor: 'middle', size: 13, tone: 'ink' });
    box(315, 174, 175, 52, { fill: 'butter', label: 'Focused Element', sub: 'Pixel-Accurate Lock' });
  `
};

export function FridaySketchCanvas({ customCode, customTitle, onProjectToScreen }) {
  const containerRef = useRef(null);
  const [activePreset, setActivePreset] = useState('architecture');
  const sessionRef = useRef(null);

  const rawCode = customCode && activePreset === 'live'
    ? customCode
    : PRESET_SKETCHES[activePreset === 'live' ? 'architecture' : activePreset];

  useEffect(() => {
    if (customCode) {
      setActivePreset('live');
    }
  }, [customCode]);

  const drawSketch = (codeText) => {
    const host = containerRef.current;
    if (!host || !codeText) return;

    if (sessionRef.current && sessionRef.current.stop) {
      try {
        sessionRef.current.stop();
      } catch (e) {}
      sessionRef.current = null;
    }
    host.innerHTML = '';

    if (window.ClickyDraw && window.ClickyDraw.live) {
      try {
        const w = 540;
        const h = 305;
        const prepared = buildClickyProgram(codeText);
        const session = window.ClickyDraw.live(
          { w, h, surface: 'card', code: prepared },
          host,
          { pace: 'off', hand: 1, width: w }
        );
        session.update(prepared, true);
        sessionRef.current = session;
        const errs = session?.report?.errors;
        if (Array.isArray(errs) && errs.length > 0) {
          const warn = document.createElement('div');
          warn.className = 'sketch-error-banner';
          warn.textContent = `Sketch notice: ${String(errs[0]?.message || errs[0])}`;
          host.appendChild(warn);
        }
      } catch (err) {
        console.error('[FridaySketchCanvas] Draw error:', err);
        const errBox = document.createElement('div');
        errBox.style.cssText = 'color: #f2706b; padding: 16px; font-size: 13px;';
        errBox.textContent = `Sketch error: ${err?.message || String(err)}`;
        host.replaceChildren(errBox);
      }
    } else {
      const waitBox = document.createElement('div');
      waitBox.style.cssText = 'color: #a1a1aa; padding: 20px; font-size: 12.5px;';
      waitBox.textContent = 'ClickyDraw Engine initializing...';
      host.replaceChildren(waitBox);
    }
  };

  useEffect(() => {
    drawSketch(rawCode);
    return () => {
      if (sessionRef.current && sessionRef.current.stop) {
        try {
          sessionRef.current.stop();
        } catch (e) {}
      }
    };
  }, [activePreset, customCode]);

  return (
    <div className="sketch-canvas-wrapper">
      <div className="sketch-toolbar">
        <span className="sketch-title">
          {activePreset === 'live' && customTitle ? customTitle : 'ClickyDraw v1.6 Studio'}
        </span>
        <div className="sketch-presets">
          {customCode && (
            <button
              className={`preset-btn ${activePreset === 'live' ? 'active' : ''}`}
              onClick={() => setActivePreset('live')}
            >
              Live
            </button>
          )}
          <button
            className={`preset-btn ${activePreset === 'architecture' ? 'active' : ''}`}
            onClick={() => setActivePreset('architecture')}
          >
            Arch
          </button>
          <button
            className={`preset-btn ${activePreset === 'neural' ? 'active' : ''}`}
            onClick={() => setActivePreset('neural')}
          >
            Graph
          </button>
          <button
            className={`preset-btn ${activePreset === 'cursor' ? 'active' : ''}`}
            onClick={() => setActivePreset('cursor')}
          >
            Glide
          </button>
          <button
            className="redraw-btn"
            onClick={() => drawSketch(rawCode)}
            title="Redraw with live pen strokes"
          >
            Redraw
          </button>
          {onProjectToScreen && (
            <button
              className="redraw-btn project-btn"
              onClick={() => {
                const labelMap = {
                  live: customTitle || 'Friday Live Sketch',
                  architecture: 'Friday Architecture',
                  neural: 'Latency & Accuracy',
                  cursor: 'Smooth Glide Protocol',
                };
                onProjectToScreen(rawCode, labelMap[activePreset] || 'Sketch Projection');
              }}
              title="Draw directly onto your desktop"
            >
              On Screen
            </button>
          )}
        </div>
      </div>
      <div
        ref={containerRef}
        className="sketch-stage"
        style={{ width: '100%', height: '315px', overflow: 'hidden' }}
      />
    </div>
  );
}
