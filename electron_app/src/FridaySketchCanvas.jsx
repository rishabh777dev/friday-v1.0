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

const EXTRA_COLORS = {
  gray: 'grey',
  grey: 'grey',
  silver: '#A1A7B3',
  metallic: '#9BA3B0',
  steel: '#8E97A4',
  cyan: '#22D3EE',
  amber: 'sun',
  yellow: 'sun',
  gold: 'sun',
  black: 'ink',
  dark: 'ink',
  green: 'mint',
  purple: 'violet',
  blue: 'sky',
};

function normalizeColorToken(val) {
  if (typeof val !== 'string') return val;
  const trimmed = val.trim();
  const key = trimmed.toLowerCase().replace(/[\s_-]+/g, '');
  return EXTRA_COLORS[key] || trimmed;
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
    const colMatch = inner.match(/color\s*:\s*(['"])([^'"]+)\1/i);
    const normCol = colMatch ? normalizeColorToken(colMatch[2]) : null;
    if (normCol) {
      out = out.replace(/color\s*:\s*(['"])[^'"]+\1/gi, `tone: ${JSON.stringify(normCol)}`);
    }
    if (/fill\s*:\s*true/i.test(out)) {
      out = out.replace(/fill\s*:\s*true/gi, `fill: ${normCol ? JSON.stringify(normCol) : "'butter'"}`);
    }
    return `{${out}}`;
  });
}

// ClickyDraw v1.6 compatibility preamble so both official primitives (rect, text, arrow([[a],[b]]))
// AND higher-level helpers (box, 2-arg/4-num arrow, line & curve, graph axes/box, color aliases, chip) run cleanly.
export function buildClickyProgram(rawCode) {
  const body = buildClickyFragment(rawCode);

  const preamble = `
var __activeTone = null;
var __colorMap = ${JSON.stringify(EXTRA_COLORS)};
var __normColor = function(c) {
  if (typeof c !== 'string') return c;
  var t = c.trim();
  var k = t.toLowerCase().replace(/[\\s_-]+/g, '');
  return __colorMap[k] || t;
};
var __nums = function(s) {
  if (typeof s !== 'string') return null;
  var m = s.match(/-?\\d+(?:\\.\\d+)?/g);
  return m ? m.map(Number) : null;
};
var __toPairs = function(input) {
  if (typeof input === 'string') {
    var ns = __nums(input);
    if (!ns) return [];
    var sp = [];
    for (var i = 0; i + 1 < ns.length; i += 2) sp.push([ns[i], ns[i + 1]]);
    return sp;
  }
  if (!Array.isArray(input)) return [];
  if (input.length >= 2 && typeof input[0] === 'number') {
    var out = [];
    for (var j = 0; j + 1 < input.length; j += 2) {
      var x = Number(input[j]), y = Number(input[j + 1]);
      if (isFinite(x) && isFinite(y)) out.push([x, y]);
    }
    return out;
  }
  var clean = [];
  for (var k = 0; k < input.length; k++) {
    var p = input[k];
    if (Array.isArray(p) && p.length >= 2 && isFinite(Number(p[0])) && isFinite(Number(p[1]))) {
      clean.push([Number(p[0]), Number(p[1])]);
    } else if (p && typeof p === 'object' && isFinite(Number(p.x)) && isFinite(Number(p.y))) {
      clean.push([Number(p.x), Number(p.y)]);
    }
  }
  return clean;
};
var __normOpts = function(o, fallbackTone) {
  var res = (typeof o === 'string') ? { tone: o } : (o ? Object.assign({}, o) : {});
  if ((res.color || res.stroke || res.border) && !res.tone) {
    res.tone = res.color || res.stroke || res.border;
    delete res.color;
  }
  if (res.strokeWidth != null && res.size == null) {
    var sw = Number(res.strokeWidth);
    if (isFinite(sw) && sw > 0) res.size = sw;
  }
  if (res.dashed != null && res.dash == null) res.dash = res.dashed;
  if (res.opacity != null && res.alpha == null && isFinite(Number(res.opacity))) res.alpha = Number(res.opacity);
  if (res.fill === true) res.fill = res.tone || fallbackTone || 'butter';
  if (res.tone) res.tone = __normColor(res.tone);
  if (typeof res.fill === 'string') res.fill = __normColor(res.fill);
  if (typeof res.labelTone === 'string') res.labelTone = __normColor(res.labelTone);
  if (!res.tone) {
    if (fallbackTone) res.tone = __normColor(fallbackTone);
    else if (__activeTone) res.tone = __normColor(__activeTone);
  }
  return res;
};
var __emitStrokeLabel = function(pts, o) {
  if (!o || !o.label || !Array.isArray(pts) || pts.length === 0) return;
  var idx = Math.floor(pts.length / 2);
  var p = pts[idx] || pts[0];
  if (Array.isArray(p) && isFinite(p[0]) && isFinite(p[1])) {
    text(p[0] + 10, p[1] - 12, String(o.label), {
      anchor: 'start',
      size: o.labelSize || 16,
      weight: 600,
      tone: o.labelTone || o.tone || 'ink',
    });
  }
};
var color = function(c) {
  __activeTone = (typeof c === 'string' && c.trim()) ? __normColor(c) : null;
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
    var pts = null, opts = null;
    if (typeof a === 'number' && typeof b === 'number' && typeof c === 'number' && typeof d === 'number') {
      pts = [[a, b], [c, d]]; opts = __normOpts(e);
    } else if (Array.isArray(a) && Array.isArray(b) && typeof b[0] === 'number') {
      pts = [a, b]; opts = __normOpts(c);
    } else {
      pts = __toPairs(a); opts = __normOpts(b);
    }
    if (pts.length < 2) return null;
    var res = orig(pts, opts);
    __emitStrokeLabel(pts, opts);
    return res;
  };
})(__origArrow);
var __origLine = line;
line = (function(orig) {
  return function(a, b, c, d, e) {
    var pts = null, opts = null;
    if (typeof a === 'number' && typeof b === 'number' && typeof c === 'number' && typeof d === 'number') {
      pts = [[a, b], [c, d]]; opts = __normOpts(e);
    } else if (Array.isArray(a) && Array.isArray(b) && typeof b[0] === 'number') {
      pts = [a, b]; opts = __normOpts(c);
    } else {
      pts = __toPairs(a); opts = __normOpts(b);
    }
    if (pts.length < 2) return null;
    var res = orig(pts, opts);
    __emitStrokeLabel(pts, opts);
    return res;
  };
})(__origLine);
var __origCurve = curve;
curve = (function(orig) {
  return function() {
    var args = Array.prototype.slice.call(arguments);
    var opts = {};
    var pts = [];
    if (args.length >= 4 && typeof args[0] === 'number') {
      var raw = [];
      for (var i = 0; i < args.length; i++) {
        if (typeof args[i] === 'number') raw.push(args[i]);
        else { opts = args[i] || {}; break; }
      }
      pts = __toPairs(raw);
    } else {
      pts = __toPairs(args[0]);
      opts = args[1] || {};
    }
    opts = __normOpts(opts);
    if (pts.length < 2) return null;
    var res = orig(pts, opts);
    __emitStrokeLabel(pts, opts);
    return res;
  };
})(__origCurve);
var __origGraph = graph;
graph = (function(orig) {
  return function(gx, gy, gw, gh, o) {
    if (Array.isArray(gx) || Array.isArray(gy)) {
      var opts = __normOpts(typeof gw === 'object' ? gw : (o || {}), 'sky');
      var p1 = __toPairs(gx);
      var p2 = __toPairs(gy);
      var axTone = opts.tone || 'sky';
      if (p1.length >= 2) __origArrow(p1, { tone: axTone, size: 2, head: 8, piece: 'graph' });
      if (p2.length >= 2) __origArrow(p2, { tone: axTone, size: 2, head: 8, piece: 'graph' });
      if (opts.yLabel && p1.length >= 1) {
        var topP = p1.slice().sort(function(a, b) { return a[1] - b[1]; })[0];
        text(topP[0] - 12, topP[1] - 10, String(opts.yLabel), { anchor: 'end', size: opts.labelSize || 17, tone: axTone });
      }
      if (opts.xLabel && p2.length >= 1) {
        var rightP = p2.slice().sort(function(a, b) { return b[0] - a[0]; })[0];
        text(rightP[0] + 12, rightP[1] + 6, String(opts.xLabel), { anchor: 'start', size: opts.labelSize || 17, tone: axTone });
      }
      var all = p1.concat(p2);
      var xs = all.map(function(p) { return p[0]; }), ys = all.map(function(p) { return p[1]; });
      var minX = xs.length ? Math.min.apply(null, xs) : 200;
      var maxX = xs.length ? Math.max.apply(null, xs) : 700;
      var minY = ys.length ? Math.min.apply(null, ys) : 200;
      var maxY = ys.length ? Math.max.apply(null, ys) : 600;
      return {
        box: { x: minX, y: minY, w: Math.max(100, maxX - minX), h: Math.max(100, maxY - minY) },
        origin: [(minX + maxX) / 2, (minY + maxY) / 2],
        plot: function(fn, po) {
          po = __normOpts(po || {});
          if (Array.isArray(fn)) {
            var pairs = __toPairs(fn);
            if (pairs.length >= 2) return curve(pairs, po);
          }
          return null;
        },
        line: function(a, b, po) { return line(a, b, po); },
        shift: function() { return null; },
        cross: function() { return null; },
        point: function() { return null; },
      };
    }
    return orig(gx, gy, gw, gh, __normOpts(o));
  };
})(__origGraph);
var __origHighlight = highlight;
highlight = (function(orig) {
  return function(a, b, c, d, o) {
    if (typeof a === 'number') return orig(a, b, c, d, __normOpts(o, 'butter'));
    return orig(a, __normOpts(b, 'butter'));
  };
})(__origHighlight);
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
if (typeof restyle === 'function') {
  var __origRestyle = restyle;
  restyle = function(id, o) {
    return __origRestyle(id, __normOpts(o));
  };
}
if (typeof recolor === 'function') {
  var __origRecolor = recolor;
  recolor = function(id, c) {
    return __origRecolor(id, typeof c === 'string' ? __normColor(c) : __normOpts(c));
  };
}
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
