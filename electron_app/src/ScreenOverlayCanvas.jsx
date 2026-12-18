import React, { useEffect, useRef, useState } from 'react';
import { buildClickyProgram, buildClickyFragment, extractClickyChips } from './FridaySketchCanvas';
import './ScreenOverlayCanvas.css';

const TONES = {
  mint: '#3E9E5C',
  coral: '#E5484D',
  sky: '#1F5FCC',
  butter: '#FFB930',
  sun: '#FF9A3C',
  lilac: '#6E5BD8',
  violet: '#6E5BD8',
  pink: '#E5484D',
  orange: '#FF9A3C',
  peach: '#F2706B',
  ink: '#1C1E24',
  black: '#1C1E24',
  grey: '#7E838D',
  gray: '#7E838D',
  silver: '#A1A7B3',
  metallic: '#9BA3B0',
  white: '#FFFFFF',
  cyan: '#1F5FCC',
  gold: '#FFB930',
  red: '#E5484D',
  blue: '#1F5FCC',
  leaf: '#3E9E5C',
};

const resolveTone = (color) => {
  if (!color) return TONES.coral;
  const lower = String(color).toLowerCase().trim();
  return TONES[lower] || color;
};

function seededNoise(seed, idx) {
  const x = Math.sin(seed * 12.9898 + idx * 78.233) * 43758.5453;
  return x - Math.floor(x) - 0.5;
}

function createHandCirclePath(cx, cy, r, seed = 1) {
  const steps = 12;
  const pts = [];
  for (let i = 0; i <= steps + 1; i++) {
    const angle = (i / steps) * Math.PI * 2;
    const wobble = (Math.sin(i * 2.1 + seed) * 0.055 + seededNoise(seed, i) * 0.05) * r;
    const rad = r + wobble;
    pts.push({
      x: cx + Math.cos(angle) * rad,
      y: cy + Math.sin(angle) * rad,
    });
  }
  let d = `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const curr = pts[i];
    const next = pts[i + 1];
    const midX = (curr.x + next.x) / 2;
    const midY = (curr.y + next.y) / 2;
    d += ` Q ${curr.x.toFixed(1)} ${curr.y.toFixed(1)}, ${midX.toFixed(1)} ${midY.toFixed(1)}`;
  }
  return d;
}

function createHandBoxPath(x, y, w, h, seed = 1) {
  const p1 = { x, y };
  const p2 = { x: x + w, y };
  const p3 = { x: x + w, y: y + h };
  const p4 = { x, y: y + h };
  const seg = (a, b, idx) => {
    const mx = (a.x + b.x) / 2 + seededNoise(seed, idx) * 6;
    const my = (a.y + b.y) / 2 + seededNoise(seed, idx + 10) * 6;
    return `Q ${mx.toFixed(1)} ${my.toFixed(1)}, ${b.x.toFixed(1)} ${b.y.toFixed(1)}`;
  };
  return `M ${p1.x.toFixed(1)} ${p1.y.toFixed(1)} ${seg(p1, p2, 1)} ${seg(p2, p3, 2)} ${seg(p3, p4, 3)} ${seg(p4, p1, 4)}`;
}

function createHandArrow(fx, fy, tx, ty) {
  const dx = tx - fx;
  const dy = ty - fy;
  const dist = Math.hypot(dx, dy) || 1;
  const nx = -dy / dist;
  const ny = dx / dist;
  const curvature = Math.min(dist * 0.22, 48);
  const cx = (fx + tx) / 2 + nx * curvature;
  const cy = (fy + ty) / 2 + ny * curvature;

  const path = `M ${fx.toFixed(1)} ${fy.toFixed(1)} Q ${cx.toFixed(1)} ${cy.toFixed(1)}, ${tx.toFixed(1)} ${ty.toFixed(1)}`;

  const tipAngle = Math.atan2(ty - cy, tx - cx);
  const headLen = 18;
  const a1 = tipAngle - Math.PI / 6;
  const a2 = tipAngle + Math.PI / 6;
  const tip1 = { x: tx - Math.cos(a1) * headLen, y: ty - Math.sin(a1) * headLen };
  const tip2 = { x: tx - Math.cos(a2) * headLen, y: ty - Math.sin(a2) * headLen };

  const headPath = `M ${tip1.x.toFixed(1)} ${tip1.y.toFixed(1)} L ${tx.toFixed(1)} ${ty.toFixed(1)} L ${tip2.x.toFixed(1)} ${tip2.y.toFixed(1)}`;
  return { path, headPath, cx, cy };
}

function createHandEllipsePath(cx, cy, rx, ry, seed = 1) {
  const steps = 14;
  const pts = [];
  for (let i = 0; i <= steps + 1; i++) {
    const angle = (i / steps) * Math.PI * 2;
    const wobble = (Math.sin(i * 2.1 + seed) * 0.045 + seededNoise(seed, i) * 0.04);
    pts.push({
      x: cx + Math.cos(angle) * rx * (1 + wobble),
      y: cy + Math.sin(angle) * ry * (1 + wobble),
    });
  }
  let d = `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const curr = pts[i];
    const next = pts[i + 1];
    const midX = (curr.x + next.x) / 2;
    const midY = (curr.y + next.y) / 2;
    d += ` Q ${curr.x.toFixed(1)} ${curr.y.toFixed(1)}, ${midX.toFixed(1)} ${midY.toFixed(1)}`;
  }
  return d;
}

function clampLabelPos(rawX, rawTopEdge, rawBottomEdge) {
  const vw = window.innerWidth || 1440;
  const x = Math.min(vw - 85, Math.max(85, rawX));
  // Avoid clipping underneath Top Notch Pill (0..64px)
  const y = rawTopEdge < 74 ? Math.min((window.innerHeight || 900) - 24, (rawBottomEdge || rawTopEdge + 60) + 28) : rawTopEdge - 14;
  return { x, y };
}

function AnimatedPathItem({ item, shouldStart, cursorRef, setCursorVisible, setCursorColor, getPaused = () => false, onDone }) {
  const pathRef = useRef(null);
  const headRef = useRef(null);
  const [phase, setPhase] = useState('waiting');
  const startedActiveRef = useRef(false);
  const finishedRef = useRef(false);

  useEffect(() => {
    if (!shouldStart || phase !== 'waiting') return;
    const el = pathRef.current;
    if (!el) return;

    setPhase('drawing');
    startedActiveRef.current = true;
    finishedRef.current = false;
    const len = el.getTotalLength ? (el.getTotalLength() || 300) : 300;
    el.style.strokeDasharray = `${len}`;
    el.style.strokeDashoffset = `${len}`;
    el.style.opacity = '1';

    if (headRef.current) {
      const hLen = headRef.current.getTotalLength ? (headRef.current.getTotalLength() || 40) : 40;
      headRef.current.style.strokeDasharray = `${hLen}`;
      headRef.current.style.strokeDashoffset = `${hLen}`;
      headRef.current.style.opacity = '0';
    }

    setCursorColor(item.color);
    setCursorVisible(true);

    const strokeMs = Math.min(1100, Math.max(400, len * 1.1));
    const headMs = headRef.current ? 210 : 0;
    const startTime = performance.now();
    let pauseStart = null;
    let pauseAccum = 0;
    let rafId = null;

    const tick = (now) => {
      if (getPaused()) {
        if (pauseStart === null) pauseStart = now;
        rafId = requestAnimationFrame(tick);
        return;
      }
      if (pauseStart !== null) {
        pauseAccum += now - pauseStart;
        pauseStart = null;
      }
      const elapsed = now - startTime - pauseAccum;
      if (elapsed < strokeMs) {
        const p = Math.min(1, elapsed / strokeMs);
        const eased = 1 - Math.pow(1 - p, 2.4);
        el.style.strokeDashoffset = `${len * (1 - eased)}`;
        try {
          const pt = el.getPointAtLength(eased * len);
          if (cursorRef.current) {
            cursorRef.current.style.transform = `translate3d(${pt.x.toFixed(1)}px, ${pt.y.toFixed(1)}px, 0)`;
          }
        } catch (e) {}
        rafId = requestAnimationFrame(tick);
      } else if (headRef.current && elapsed < strokeMs + headMs) {
        el.style.strokeDashoffset = '0';
        const hEl = headRef.current;
        const hLen = hEl.getTotalLength ? (hEl.getTotalLength() || 40) : 40;
        hEl.style.opacity = '1';
        const hp = Math.min(1, (elapsed - strokeMs) / headMs);
        hEl.style.strokeDashoffset = `${hLen * (1 - hp)}`;
        try {
          const pt = hEl.getPointAtLength(hp * hLen);
          if (cursorRef.current) {
            cursorRef.current.style.transform = `translate3d(${pt.x.toFixed(1)}px, ${pt.y.toFixed(1)}px, 0)`;
          }
        } catch (e) {}
        rafId = requestAnimationFrame(tick);
      } else {
        el.style.strokeDashoffset = '0';
        if (headRef.current) {
          headRef.current.style.strokeDashoffset = '0';
          headRef.current.style.opacity = '1';
        }
        finishedRef.current = true;
        startedActiveRef.current = false;
        setPhase('done');
        onDone(item.id);
      }
    };

    rafId = requestAnimationFrame(tick);
    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      if (startedActiveRef.current && !finishedRef.current) {
        finishedRef.current = true;
        startedActiveRef.current = false;
        onDone(item.id);
      }
    };
  }, [shouldStart]);

  return (
    <g className={`overlay-item ${item.fading ? 'fading' : ''}`}>
      {item.fill && (
        <path
          d={item.path}
          fill={item.color}
          fillOpacity={phase === 'done' ? 0.24 : 0}
          style={{ transition: 'fill-opacity 0.35s cubic-bezier(0.23, 1, 0.32, 1)' }}
        />
      )}
      <path
        ref={pathRef}
        d={item.path}
        fill="none"
        stroke={item.color}
        strokeWidth={item.strokeWidth || 4}
        strokeLinecap="round"
        strokeLinejoin="round"
        style={{
          opacity: phase === 'waiting' ? 0 : 1,
          filter: 'drop-shadow(0 1px 2px rgba(255,255,255,0.45)) drop-shadow(0 2px 6px rgba(0,0,0,0.45))',
        }}
      />
      {item.headPath && (
        <path
          ref={headRef}
          d={item.headPath}
          fill="none"
          stroke={item.color}
          strokeWidth={item.strokeWidth || 4}
          strokeLinecap="round"
          strokeLinejoin="round"
          style={{
            opacity: 0,
            filter: 'drop-shadow(0 1px 2px rgba(255,255,255,0.45)) drop-shadow(0 2px 6px rgba(0,0,0,0.45))',
          }}
        />
      )}
      {item.label && phase === 'done' && (
        <text
          x={item.labelX}
          y={item.labelY}
          textAnchor="middle"
          className="hand-label"
          fill={item.color}
        >
          {item.label}
        </text>
      )}
    </g>
  );
}

// Shared 60fps Stylus Cursor Tracker across ClickyDraw SVG mask & word elements
function parseAnimSeconds(val) {
  if (!val) return 0;
  const n = parseFloat(String(val));
  if (!Number.isFinite(n)) return 0;
  return String(val).includes('ms') ? n / 1000 : n;
}

function attachClickyPenTracker({
  hostEl,
  cursorRef,
  setCursorVisible,
  setCursorColor,
  penColor = '#FF9A3C',
  getPaused = () => false,
}) {
  if (!hostEl) return () => {};
  const seen = new WeakSet();
  const trackQueue = [];
  let rafId = null;
  let stopped = false;
  let lastPt = null;
  let hideTimer = null;

  const enqueueNewNodes = () => {
    const svg = hostEl.querySelector('svg');
    if (!svg) return;
    const maskPaths = Array.from(svg.querySelectorAll('defs mask path'));
    const hlPaths = Array.from(svg.querySelectorAll('#hl path'));
    const wordNodes = Array.from(svg.querySelectorAll('#words text'));
    const candidates = [
      ...maskPaths.map((el) => ({ el, kind: 'path' })),
      ...hlPaths.map((el) => ({ el, kind: 'path' })),
      ...wordNodes.map((el) => ({ el, kind: 'text' })),
    ];
    const nowSec = performance.now() / 1000;
    const added = [];
    for (const item of candidates) {
      if (seen.has(item.el)) continue;
      seen.add(item.el);
      const st = item.el.style;
      const delay = parseAnimSeconds(st.animationDelay);
      const dur = Math.max(0.14, parseAnimSeconds(st.animationDuration) || 0.38);
      added.push({
        el: item.el,
        svg,
        kind: item.kind,
        start: nowSec + delay,
        end: nowSec + delay + dur,
      });
    }
    if (added.length) {
      added.sort((a, b) => a.start - b.start);
      trackQueue.push(...added);
      trackQueue.sort((a, b) => a.start - b.start);
      if (hideTimer) {
        clearTimeout(hideTimer);
        hideTimer = null;
      }
      setCursorColor(penColor);
      setCursorVisible(true);
      if (!rafId) rafId = requestAnimationFrame(tick);
    }
  };

  const toViewportPt = (svg, pt) => {
    try {
      const ctm = svg.getScreenCTM();
      if (!ctm) return null;
      const p = svg.createSVGPoint();
      p.x = pt.x;
      p.y = pt.y;
      const t = p.matrixTransform(ctm);
      return { x: t.x, y: t.y };
    } catch (e) {
      return null;
    }
  };

  let pauseDeltaAccum = 0;
  let pauseStart = null;

  const tick = () => {
    if (stopped) return;
    const rawNow = performance.now() / 1000;
    if (getPaused()) {
      if (pauseStart === null) pauseStart = rawNow;
      rafId = requestAnimationFrame(tick);
      return;
    }
    if (pauseStart !== null) {
      pauseDeltaAccum += rawNow - pauseStart;
      pauseStart = null;
    }
    const now = rawNow - pauseDeltaAccum;

    while (trackQueue.length > 0 && trackQueue[0].end < now - 0.05) {
      trackQueue.shift();
    }

    if (trackQueue.length === 0) {
      rafId = null;
      hideTimer = setTimeout(() => {
        if (!stopped && trackQueue.length === 0) setCursorVisible(false);
      }, 240);
      return;
    }

    const active = trackQueue.find((it) => now >= it.start && now <= it.end);
    let targetScreen = null;

    if (active) {
      const p = Math.min(1, Math.max(0, (now - active.start) / Math.max(0.05, active.end - active.start)));
      const eased = 1 - Math.pow(1 - p, 2);
      if (active.kind === 'path') {
        try {
          const len = active.el.getTotalLength?.() || 0;
          if (len > 1) {
            const pt = active.el.getPointAtLength(eased * len);
            targetScreen = toViewportPt(active.svg, pt);
          }
        } catch (e) {}
      } else {
        try {
          const rect = active.el.getBoundingClientRect();
          if (rect.width > 0) {
            targetScreen = {
              x: rect.left + rect.width * eased,
              y: rect.top + rect.height * 0.72 + Math.sin(eased * Math.PI * 5) * 2.5,
            };
          }
        } catch (e) {}
      }
      if (targetScreen) lastPt = targetScreen;
    } else if (trackQueue[0] && now < trackQueue[0].start && lastPt) {
      // Smooth pen flight arc toward next stroke's start point
      const upcoming = trackQueue[0];
      let dest = null;
      if (upcoming.kind === 'path') {
        try {
          const pt0 = upcoming.el.getPointAtLength?.(0);
          if (pt0) dest = toViewportPt(upcoming.svg, pt0);
        } catch (e) {}
      } else {
        try {
          const rect = upcoming.el.getBoundingClientRect();
          if (rect.width > 0) dest = { x: rect.left, y: rect.top + rect.height * 0.72 };
        } catch (e) {}
      }
      if (dest) {
        const span = Math.max(0.12, upcoming.start - Math.max(upcoming.start - 0.55, now));
        const fp = Math.min(1, Math.max(0, 1 - (upcoming.start - now) / span));
        const lift = Math.sin(Math.PI * fp) * -18;
        targetScreen = {
          x: lastPt.x + (dest.x - lastPt.x) * fp,
          y: lastPt.y + (dest.y - lastPt.y) * fp + lift,
        };
      }
    }

    if (targetScreen && cursorRef?.current) {
      cursorRef.current.style.transform = `translate3d(${targetScreen.x.toFixed(1)}px, ${targetScreen.y.toFixed(1)}px, 0)`;
    }

    rafId = requestAnimationFrame(tick);
  };

  const observer = new MutationObserver(() => enqueueNewNodes());
  observer.observe(hostEl, { childList: true, subtree: true });
  enqueueNewNodes();

  return () => {
    stopped = true;
    observer.disconnect();
    if (rafId) cancelAnimationFrame(rafId);
    if (hideTimer) clearTimeout(hideTimer);
  };
}

function measureClickyScriptExtent(rawCode) {
  const src = String(rawCode || '');
  let maxX = 0;
  let maxY = 0;
  let shapeCount = 0;

  // Box / rect / graph / highlight (x, y, w, h)
  for (const m of src.matchAll(/\b(?:box|rect|graph|highlight)\s*\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)/gi)) {
    maxX = Math.max(maxX, Number(m[1]) + Number(m[3]));
    maxY = Math.max(maxY, Number(m[2]) + Number(m[4]));
    shapeCount += 1;
  }
  // Circle (x, y, r)
  for (const m of src.matchAll(/\bcircle\s*\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)/gi)) {
    const r = Number(m[3]);
    maxX = Math.max(maxX, Number(m[1]) + r);
    maxY = Math.max(maxY, Number(m[2]) + r);
    shapeCount += 1;
  }
  // Ellipse (x, y, rx, ry)
  for (const m of src.matchAll(/\bellipse\s*\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)/gi)) {
    maxX = Math.max(maxX, Number(m[1]) + Number(m[3]));
    maxY = Math.max(maxY, Number(m[2]) + Number(m[4]));
    shapeCount += 1;
  }
  // Coordinate pairs [x, y], flat coordinate arrays [x1, y1, x2, y2, ...], and text(x, y, ...)
  for (const m of src.matchAll(/\[([\d\s.,-]+)\]/g)) {
    const nums = m[1].match(/-?\d+(?:\.\d+)?/g);
    if (nums && nums.length >= 2) {
      for (let idx = 0; idx + 1 < nums.length; idx += 2) {
        const px = Number(nums[idx]);
        const py = Number(nums[idx + 1]);
        if (px >= 0 && px <= 1600 && py >= 0 && py <= 1050) {
          maxX = Math.max(maxX, px);
          maxY = Math.max(maxY, py);
        }
      }
    }
  }
  for (const m of src.matchAll(/\btext\s*\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)/gi)) {
    maxX = Math.max(maxX, Number(m[1]) + 110);
    maxY = Math.max(maxY, Number(m[2]) + 28);
    shapeCount += 1;
  }
  shapeCount += (src.match(/\b(?:arrow|line|curve|timeline|poly)\s*\(/gi) || []).length;

  return { maxX, maxY, shapeCount };
}

function computeDynamicBoardSize(rawCode, dockMode, sizeHint) {
  const hint = String(sizeHint || 'auto').toLowerCase().trim();
  const isSideDock = dockMode === 'right' || dockMode === 'left' || dockMode === 'side';
  const vw = (typeof window !== 'undefined' && window.innerWidth) ? window.innerWidth : 1440;
  const vh = (typeof window !== 'undefined' && window.innerHeight) ? window.innerHeight : 900;
  const { maxX, maxY, shapeCount } = measureClickyScriptExtent(rawCode);

  let baseW = isSideDock ? 440 : 620;
  let baseH = isSideDock ? 480 : 390;
  if (hint === 'compact' || hint === 'small') {
    baseW = isSideDock ? 390 : 480;
    baseH = isSideDock ? 340 : 300;
  } else if (hint === 'wide' || hint === 'large') {
    baseW = isSideDock ? 500 : 760;
    baseH = isSideDock ? 540 : 470;
  } else if (shapeCount > 0 && shapeCount <= 3 && maxX > 0 && maxX <= 460 && maxY <= 300) {
    baseW = Math.max(400, Math.min(isSideDock ? 440 : 520, Math.round(maxX + 48)));
    baseH = Math.max(270, Math.min(440, Math.round(maxY + 44)));
  }

  // Always expand ClickyDraw virtual canvas enough so shapes never clip off right/bottom edges
  const calcW = Math.min(Math.max(baseW, maxX > 0 ? Math.ceil(maxX + 44) : baseW), 1080);
  const calcH = Math.min(Math.max(baseH, maxY > 0 ? Math.ceil(maxY + 44) : baseH), 740);
  const cardMaxPx = isSideDock ? Math.min(540, Math.round(vw * 0.44)) : Math.min(920, Math.round(vw * 0.78));
  const displayW = Math.max(360, Math.min(cardMaxPx, calcW));
  const maxAllowedH = Math.max(280, vh - 170);
  const scaleFactor = calcH > maxAllowedH ? maxAllowedH / calcH : 1;

  return {
    boardW: calcW,
    boardH: calcH,
    cardW: Math.round(Math.min(displayW, calcW * scaleFactor)),
  };
}

// Synchronizes ClickyDraw 'external' pacer to live audio onset + speaking progress, with graceful muted fallback
function attachExternalSpeechPacer(session, { waitForAudio = true, isAudioActive = () => false, getPaused = () => false, baseWps = 3.8 } = {}) {
  if (!session || typeof session.spoken !== 'function') {
    return { notifyAudioOnset: () => {}, pushSpokenWords: () => {}, stop: () => {} };
  }
  let started = !waitForAudio || isAudioActive();
  let wordsSpoken = 0;
  let stopped = false;
  let lastTick = performance.now();

  const fallbackTimer = waitForAudio && !started
    ? setTimeout(() => {
        if (!stopped && !started) {
          started = true;
          lastTick = performance.now();
        }
      }, 1600)
    : null;

  const intervalId = setInterval(() => {
    if (stopped || !started || getPaused()) {
      lastTick = performance.now();
      return;
    }
    const now = performance.now();
    const dt = Math.min(0.25, Math.max(0.02, (now - lastTick) / 1000));
    lastTick = now;
    wordsSpoken += baseWps * dt;
    try {
      session.spoken(Math.floor(wordsSpoken), session.now ? session.now() : undefined);
    } catch (_) {}
  }, 90);

  return {
    notifyAudioOnset: () => {
      if (!stopped && !started) {
        started = true;
        lastTick = performance.now();
        try {
          session.spoken(Math.max(1, Math.floor(wordsSpoken)), session.now ? session.now() : undefined);
        } catch (_) {}
      }
    },
    pushSpokenWords: (nWords) => {
      if (!stopped && Number.isFinite(nWords) && nWords > wordsSpoken) {
        started = true;
        wordsSpoken = nWords;
        try {
          session.spoken(Math.floor(wordsSpoken), session.now ? session.now() : undefined);
        } catch (_) {}
      }
    },
    stop: () => {
      stopped = true;
      if (fallbackTimer) clearTimeout(fallbackTimer);
      clearInterval(intervalId);
    },
  };
}

// Transparent Direct-On-Screen ClickyDraw Renderer (NO dark obscuring card over desktop!)
function ClickyScriptTransparentLayer({
  item,
  onFallback,
  cursorRef,
  setCursorVisible,
  setCursorColor,
  getPaused,
  isAudioActive,
  onRegisterBoardApi,
}) {
  const hostRef = useRef(null);
  const sessionRef = useRef(null);
  const pausedRef = useRef(false);

  useEffect(() => {
    const host = hostRef.current;
    if (!host || !item.code) return;
    host.innerHTML = '';
    pausedRef.current = Boolean(getPaused?.());

    const { maxX, maxY } = measureClickyScriptExtent(item.code);
    const stageW = Math.max(Math.min(1040, Math.max(600, window.innerWidth - 160)), maxX > 0 ? Math.ceil(maxX + 48) : 640);
    const stageH = Math.max(Math.min(680, Math.max(400, window.innerHeight - 120)), maxY > 0 ? Math.ceil(maxY + 48) : 420);
    let verifyTimer = null;
    let detachTracker = null;
    let pacerHandle = null;

    if (window.ClickyDraw && window.ClickyDraw.live) {
      try {
        const prepared = buildClickyProgram(item.code);
        const hasSay = /\bsay\s*\(/i.test(item.code);
        const paceMode = hasSay ? 'speech' : 'off';
        const session = window.ClickyDraw.live(
          { w: stageW, h: stageH, surface: 'sky', code: prepared },
          host,
          { pace: paceMode, speech: hasSay ? 'external' : 'estimate', wps: 3.8, maxSpread: 0.65, gap: 0.12, hand: 1, width: stageW }
        );
        session.update(prepared, true);
        sessionRef.current = session;

        if (hasSay) {
          pacerHandle = attachExternalSpeechPacer(session, {
            waitForAudio: item.waitForAudio !== false,
            isAudioActive,
            getPaused: () => pausedRef.current || Boolean(getPaused?.()),
            baseWps: 3.8,
          });
        }

        detachTracker = attachClickyPenTracker({
          hostEl: host,
          cursorRef,
          setCursorVisible,
          setCursorColor,
          penColor: '#FF9A3C',
          getPaused: () => pausedRef.current || Boolean(getPaused?.()),
        });

        onRegisterBoardApi?.(item.id, {
          pause: () => {
            pausedRef.current = true;
            try { session.pause?.(); } catch (e) {}
            host.querySelectorAll('path, text').forEach((n) => {
              if (n.style.animation) n.style.animationPlayState = 'paused';
            });
          },
          resume: () => {
            pausedRef.current = false;
            try { session.resume?.(); } catch (e) {}
            host.querySelectorAll('path, text').forEach((n) => {
              if (n.style.animation) n.style.animationPlayState = 'running';
            });
          },
          notifyAudioOnset: () => pacerHandle?.notifyAudioOnset?.(),
          pushSpokenWords: (n) => pacerHandle?.pushSpokenWords?.(n),
          applyEdit: (editCode, opPayload) => {
            try {
              if (opPayload && session.edit) {
                session.edit(opPayload);
              } else if (editCode && session.continueTurn) {
                try { session.finishNow?.(); } catch (_) {}
                const prepFrag = buildClickyFragment(editCode);
                const info = session.continueTurn();
                session.update(`${info.kept}\n__turn(${info.turn}, ${info.keep});\n${prepFrag}`, true);
              }
            } catch (e) {
              console.warn('[ClickyScriptTransparentLayer] Live edit notice:', e);
            }
          },
        });

        verifyTimer = setTimeout(() => {
          const hasInk = host.querySelector('#main path, #main circle, #main ellipse, #main rect, #under path, #words text');
          const hasErrors = Array.isArray(session?.report?.errors) && session.report.errors.length > 0;
          if (hasErrors) {
            console.warn('[ClickyScriptTransparentLayer] Script errors:', session.report.errors);
          }
          if (!hasInk && (hasErrors || !hasSay)) {
            console.warn('[ClickyScriptTransparentLayer] 0 marks rendered; falling back.');
            if (onFallback) onFallback(item);
          }
        }, 320);
      } catch (err) {
        console.error('[ClickyScriptTransparentLayer] Render error:', err);
        if (onFallback) onFallback(item);
      }
    }

    return () => {
      if (verifyTimer) clearTimeout(verifyTimer);
      onRegisterBoardApi?.(item.id, null);
      if (pacerHandle) pacerHandle.stop();
      if (detachTracker) detachTracker();
      if (sessionRef.current && sessionRef.current.stop) {
        try {
          sessionRef.current.stop();
        } catch (e) {}
      }
    };
  }, [item.id, item.code]);

  return (
    <div className={`overlay-item clicky-screen-sketch-transparent ${item.fading ? 'fading' : ''}`}>
      <div className="clicky-screen-sketch-host" ref={hostRef} />
    </div>
  );
}

// HeyClicky Cream Paper Whiteboard Card (Draggable, Pinnable, Live Pen + Follow-Up Chips)
function TeacherPaperBoard({
  item,
  onClose,
  onPinChange,
  onChipClick,
  cursorRef,
  setCursorVisible,
  setCursorColor,
  isAudioActive,
  onRegisterBoardApi,
}) {
  const stageRef = useRef(null);
  const sessionRef = useRef(null);
  const pausedRef = useRef(false);
  const [pinned, setPinned] = useState(Boolean(item.pinned));
  const [dragPos, setDragPos] = useState(null);
  const dragOriginRef = useRef(null);

  const inlineChips = extractClickyChips(item.code || '');
  const allChips = [...new Set([...(item.chips || []), ...inlineChips])].slice(0, 4);
  const dockMode = (item.dock || 'center').toLowerCase();
  const { boardW, boardH, cardW } = computeDynamicBoardSize(item.code || '', dockMode, item.size);

  useEffect(() => {
    const host = stageRef.current;
    if (!host || !item.code) return;
    host.innerHTML = '';
    pausedRef.current = false;

    let detachTracker = null;
    let verifyBoardTimer = null;
    let pacerHandle = null;
    if (window.ClickyDraw && window.ClickyDraw.live) {
      try {
        const prepared = buildClickyProgram(item.code);
        const hasSay = /\bsay\s*\(/i.test(item.code);
        const session = window.ClickyDraw.live(
          { w: boardW, h: boardH, surface: 'card', code: prepared },
          host,
          { pace: hasSay ? 'speech' : 'off', speech: hasSay ? 'external' : 'estimate', wps: 3.8, maxSpread: 0.65, gap: 0.12, hand: 1, width: boardW }
        );
        session.update(prepared, true);
        sessionRef.current = session;
        if (hasSay) {
          pacerHandle = attachExternalSpeechPacer(session, {
            waitForAudio: item.waitForAudio !== false,
            isAudioActive,
            getPaused: () => pausedRef.current,
            baseWps: 3.8,
          });
        }
        verifyBoardTimer = setTimeout(() => {
          const errs = session?.report?.errors;
          if (Array.isArray(errs) && errs.length > 0) {
            console.warn('[TeacherPaperBoard] Script reported errors:', errs);
          }
          const drawnCount = host.querySelectorAll('svg path, svg circle, svg rect, svg ellipse, svg text').length;
          if (drawnCount === 0) {
            const safeTitle = JSON.stringify(String(item.title || 'Friday Whiteboard'));
            const safeNote = JSON.stringify(String(item.text || item.label || 'Visual summary ready'));
            const rescue = buildClickyProgram(
              `box(36, 36, ${boardW - 72}, 68, { fill: 'butter', label: ${safeTitle} });\narrow([${Math.round(boardW / 2)}, 112], [${Math.round(boardW / 2)}, 164], { tone: 'sky' });\nbox(36, 170, ${boardW - 72}, 78, { fill: 'mint', label: ${safeNote} });`
            );
            try {
              session.update(rescue, true);
            } catch (_e) {}
          }
        }, 420);
        detachTracker = attachClickyPenTracker({
          hostEl: host,
          cursorRef,
          setCursorVisible,
          setCursorColor,
          penColor: '#FF9A3C',
          getPaused: () => pausedRef.current,
        });

        onRegisterBoardApi?.(item.id, {
          pause: () => {
            pausedRef.current = true;
            try { session.pause?.(); } catch (e) {}
            host.querySelectorAll('path, text').forEach((n) => {
              if (n.style.animation) n.style.animationPlayState = 'paused';
            });
          },
          resume: () => {
            pausedRef.current = false;
            try { session.resume?.(); } catch (e) {}
            host.querySelectorAll('path, text').forEach((n) => {
              if (n.style.animation) n.style.animationPlayState = 'running';
            });
          },
          notifyAudioOnset: () => pacerHandle?.notifyAudioOnset?.(),
          pushSpokenWords: (n) => pacerHandle?.pushSpokenWords?.(n),
          applyEdit: (editCode, opPayload) => {
            try {
              if (opPayload && session.edit) {
                session.edit(opPayload);
              } else if (editCode && session.continueTurn) {
                try { session.finishNow?.(); } catch (_) {}
                const prepFrag = buildClickyFragment(editCode);
                const info = session.continueTurn();
                session.update(`${info.kept}\n__turn(${info.turn}, ${info.keep});\n${prepFrag}`, true);
              }
            } catch (e) {
              console.warn('[TeacherPaperBoard] Live edit notice:', e);
            }
          },
        });
      } catch (err) {
        console.error('[TeacherPaperBoard] Render error:', err);
      }
    }

    return () => {
      if (verifyBoardTimer) clearTimeout(verifyBoardTimer);
      onRegisterBoardApi?.(item.id, null);
      if (pacerHandle) pacerHandle.stop();
      if (detachTracker) detachTracker();
      if (sessionRef.current && sessionRef.current.stop) {
        try { sessionRef.current.stop(); } catch (e) {}
      }
    };
  }, [item.id, item.code]);

  useEffect(() => {
    const onMove = (e) => {
      if (!dragOriginRef.current) return;
      const dx = e.clientX - dragOriginRef.current.sx;
      const dy = e.clientY - dragOriginRef.current.sy;
      setDragPos({
        left: Math.max(12, Math.min((window.innerWidth || 1440) - cardW - 24, dragOriginRef.current.ox + dx)),
        top: Math.max(56, Math.min((window.innerHeight || 900) - 180, dragOriginRef.current.oy + dy)),
      });
    };
    const onUp = () => { dragOriginRef.current = null; };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    return () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
  }, [cardW]);

  const computeBaseStyle = () => {
    if (dragPos) return { left: dragPos.left, top: dragPos.top, width: `${cardW + 26}px` };
    if (dockMode === 'left') return { left: 26, top: 84, width: `${cardW + 26}px` };
    if (dockMode === 'right' || dockMode === 'side') return { right: 26, top: 84, width: `${cardW + 26}px` };
    return {
      left: Math.max(24, Math.round(((window.innerWidth || 1440) - (cardW + 26)) / 2)),
      top: 86,
      width: `${cardW + 26}px`,
    };
  };

  return (
    <div
      className={`overlay-item paper-board-wrapper ${item.fading ? 'fading' : ''}`}
      style={computeBaseStyle()}
      onMouseEnter={() => window.livekitBridge?.setOverlayIgnoreMouse?.(false)}
      onMouseLeave={() => {
        if (!dragOriginRef.current) window.livekitBridge?.setOverlayIgnoreMouse?.(true);
      }}
    >
      <div className="paper-board-card" data-board={item.board || 'grid'}>
        <div
          className="paper-board-chrome"
          onPointerDown={(e) => {
            if (e.target.closest('button')) return;
            const rect = e.currentTarget.closest('.paper-board-wrapper')?.getBoundingClientRect();
            if (rect) {
              dragOriginRef.current = { sx: e.clientX, sy: e.clientY, ox: rect.left, oy: rect.top };
            }
          }}
        >
          <div className="paper-chrome-dots" aria-hidden="true">
            <span className="paper-dot" />
            <span className="paper-dot" />
            <span className="paper-dot" />
          </div>
          <span className="paper-chrome-title">{item.title || 'Friday Whiteboard'}</span>
          <div className="paper-chrome-actions">
            <button
              type="button"
              className={`paper-action-btn ${pinned ? 'pinned' : ''}`}
              title={pinned ? 'Unpin board' : 'Pin board on screen'}
              onClick={() => {
                const next = !pinned;
                setPinned(next);
                onPinChange?.(item.id, next);
              }}
            >
              {pinned ? '●' : '○'}
            </button>
            <button
              type="button"
              className="paper-action-btn"
              title="Close whiteboard"
              onClick={() => {
                window.livekitBridge?.setOverlayIgnoreMouse?.(true);
                onClose?.(item.id);
              }}
            >
              ×
            </button>
          </div>
        </div>
        <div className="paper-board-stage" ref={stageRef} />
      </div>

      {allChips.length > 0 && (
        <div className="paper-chips-row">
          {allChips.map((chipLabel) => (
            <button
              key={chipLabel}
              type="button"
              className="paper-followup-chip"
              onClick={() => onChipClick?.(chipLabel)}
            >
              <span className="paper-chip-badge">?</span>
              <span>{chipLabel}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function ScreenOverlayCanvas() {
  const [items, setItems] = useState([]);
  const [activePathId, setActivePathId] = useState(null);
  const [completedIds, setCompletedIds] = useState(new Set());
  const [cursorVisible, setCursorVisible] = useState(false);
  const [cursorColor, setCursorColor] = useState('#E5484D');

  const cursorRef = useRef(null);
  const pathQueueRef = useRef([]);
  const drawingActiveRef = useRef(false);
  const wsRef = useRef(null);
  const timersRef = useRef(new Set());
  const clearTimerRef = useRef(null);
  const pinnedIdsRef = useRef(new Set());
  const boardApisRef = useRef(new Map());
  const globalPausedRef = useRef(false);
  const audioActiveRef = useRef(false);
  const displayInfoRef = useRef({ boundsX: 0, boundsY: 0, scaleFactor: window.devicePixelRatio || 1 });

  useEffect(() => {
    const hasBoard = items.some((it) => it.type === 'paper_board');
    window.livekitBridge?.setOverlayInteractive?.(hasBoard);
    if (!hasBoard) {
      window.livekitBridge?.setOverlayIgnoreMouse?.(true);
    }
  }, [items]);

  const scheduleTimer = (fn, ms) => {
    const tid = setTimeout(() => {
      timersRef.current.delete(tid);
      fn();
    }, ms);
    timersRef.current.add(tid);
    return tid;
  };

  const advanceQueue = () => {
    if (drawingActiveRef.current) return;
    if (pathQueueRef.current.length === 0) {
      scheduleTimer(() => {
        if (!drawingActiveRef.current && pathQueueRef.current.length === 0) {
          setCursorVisible(false);
        }
      }, 260);
      return;
    }
    const nextId = pathQueueRef.current.shift();
    drawingActiveRef.current = true;
    setActivePathId(nextId);
  };

  const handlePathDone = (id) => {
    setCompletedIds((prev) => {
      const next = new Set(prev);
      next.add(id);
      return next;
    });
    drawingActiveRef.current = false;
    setActivePathId(null);
    scheduleTimer(advanceQueue, 85);
  };

  useEffect(() => {
    let wsReconnectTimer = null;
    let isMounted = true;

    async function sendDisplayMetrics(ws) {
      let boundsX = 0;
      let boundsY = 0;
      let scaleFactor = window.devicePixelRatio || 1;
      if (window.livekitBridge && window.livekitBridge.getDisplayInfo) {
        try {
          const info = await window.livekitBridge.getDisplayInfo();
          boundsX = info.bounds?.x || 0;
          boundsY = info.bounds?.y || 0;
          scaleFactor = info.scaleFactor || scaleFactor;
        } catch (e) {}
      }
      displayInfoRef.current = { boundsX, boundsY, scaleFactor };
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({
          type: 'display_metrics',
          width: window.innerWidth,
          height: window.innerHeight,
          dpr: scaleFactor,
          boundsX,
          boundsY,
        }));
      }
    }

    function connectBridge() {
      if (!isMounted) return;
      try {
        const ws = new WebSocket('ws://127.0.0.1:8765');
        wsRef.current = ws;

        ws.onopen = () => {
          console.log('[ScreenOverlay] Connected to Friday UI Bridge');
          sendDisplayMetrics(ws);
        };

        ws.onmessage = (event) => {
          try {
            const data = JSON.parse(event.data);
            if (data.type === 'overlay_draw') {
              handleDrawEvent(data);
            } else if (data.type === 'overlay_clear') {
              clearAllDrawings();
            } else if (data.type === 'state') {
              const st = String(data.state || '').toLowerCase();
              if (st === 'speaking') {
                audioActiveRef.current = true;
                boardApisRef.current.forEach((api) => api?.notifyAudioOnset?.());
              } else if (st === 'breathing' || st === 'muted' || st === 'standby') {
                audioActiveRef.current = false;
              }
            } else if (data.type === 'command') {
              if (data.command === 'clear_screen' || data.command === 'overlay_clear') {
                clearAllDrawings();
              } else if (data.command === 'board_pause') {
                globalPausedRef.current = true;
                boardApisRef.current.forEach((api) => api?.pause?.());
              } else if (data.command === 'board_resume') {
                globalPausedRef.current = false;
                boardApisRef.current.forEach((api) => api?.resume?.());
              } else if (data.command === 'audio_onset') {
                audioActiveRef.current = true;
                boardApisRef.current.forEach((api) => api?.notifyAudioOnset?.());
              } else if (data.command === 'audio_idle') {
                audioActiveRef.current = false;
              } else if (data.command === 'spoken_words' && typeof data.words === 'number') {
                audioActiveRef.current = true;
                boardApisRef.current.forEach((api) => api?.pushSpokenWords?.(data.words));
              }
            }
          } catch (e) {
            console.error('[ScreenOverlay] Error handling message:', e);
          }
        };

        ws.onclose = () => {
          if (isMounted) wsReconnectTimer = setTimeout(connectBridge, 1400);
        };

        ws.onerror = () => {
          try { ws.close(); } catch (e) {}
        };
      } catch (err) {
        if (isMounted) wsReconnectTimer = setTimeout(connectBridge, 1400);
      }
    }

    connectBridge();
    const onResize = () => sendDisplayMetrics(wsRef.current);
    window.addEventListener('resize', onResize);
    const unsubDisplay = window.livekitBridge?.onDisplayMetricsChanged?.(() => {
      sendDisplayMetrics(wsRef.current);
    });

    return () => {
      isMounted = false;
      window.removeEventListener('resize', onResize);
      if (unsubDisplay) unsubDisplay();
      if (wsReconnectTimer) clearTimeout(wsReconnectTimer);
      if (clearTimerRef.current) clearTimeout(clearTimerRef.current);
      timersRef.current.forEach((tid) => clearTimeout(tid));
      timersRef.current.clear();
      if (wsRef.current) wsRef.current.close();
    };
  }, []);

  const removeItemById = (id) => {
    pinnedIdsRef.current.delete(id);
    pathQueueRef.current = pathQueueRef.current.filter((qid) => qid !== id);
    setItems((prev) => prev.filter((it) => it.id !== id));
    setCompletedIds((prev) => {
      if (!prev.has(id)) return prev;
      const next = new Set(prev);
      next.delete(id);
      return next;
    });
  };

  const clearAllDrawings = () => {
    globalPausedRef.current = false;
    pathQueueRef.current = [];
    pinnedIdsRef.current.clear();
    drawingActiveRef.current = false;
    setActivePathId(null);
    setCursorVisible(false);
    if (clearTimerRef.current) {
      clearTimeout(clearTimerRef.current);
      clearTimerRef.current = null;
    }
    timersRef.current.forEach((tid) => clearTimeout(tid));
    timersRef.current.clear();
    setItems((prev) => prev.map((it) => ({ ...it, fading: true })));
    clearTimerRef.current = setTimeout(() => {
      clearTimerRef.current = null;
      setItems([]);
      setCompletedIds(new Set());
    }, 460);
  };

  const scheduleBoardExpiry = (id, durationSec) => {
    const fadeDelay = Math.max(250, (durationSec - 0.5) * 1000);
    scheduleTimer(() => {
      if (pinnedIdsRef.current.has(id)) return;
      setItems((prev) => prev.map((it) => (it.id === id ? { ...it, fading: true } : it)));
    }, fadeDelay);

    scheduleTimer(() => {
      if (pinnedIdsRef.current.has(id)) return;
      removeItemById(id);
    }, durationSec * 1000);
  };

  const addItem = (itemConfig) => {
    if (clearTimerRef.current) {
      clearTimeout(clearTimerRef.current);
      clearTimerRef.current = null;
      setItems((prev) => prev.filter((it) => !it.fading));
    }
    const id = `item_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    const duration = itemConfig.duration || 8.0;
    const newItem = { ...itemConfig, id, fading: false };
    if (itemConfig.pinned) pinnedIdsRef.current.add(id);

    setItems((prev) => {
      // Switching lesson mode (paper_board <-> transparent teach) replaces prior unpinned boards/sketches cleanly
      const base = (itemConfig.type === 'paper_board' || itemConfig.replaceBoards)
        ? prev.filter((it) => pinnedIdsRef.current.has(it.id) || (it.type !== 'paper_board' && it.type !== 'clicky_transparent'))
        : prev;
      return [...base, newItem];
    });

    if (itemConfig.type === 'path') {
      pathQueueRef.current.push(id);
      if (!drawingActiveRef.current) {
        scheduleTimer(advanceQueue, 20);
      }
    }

    if (!itemConfig.pinned) {
      scheduleBoardExpiry(id, duration);
    }
    return id;
  };

  const handleClickyFallback = (failedItem) => {
    const parsed = parseSimpleOverlayStatements(failedItem.code || '', failedItem.duration || 12);
    if (parsed.length > 0) {
      setItems((prev) => prev.filter((it) => it.id !== failedItem.id));
      parsed.forEach((p) => addItem(p));
    }
  };

  const mapCoords = (data) => {
    const isPhysical = data.coord_space === 'physical';
    const dpr = isPhysical ? (displayInfoRef.current.scaleFactor || window.devicePixelRatio || 1) : 1;
    const bx = isPhysical ? (displayInfoRef.current.boundsX || 0) : 0;
    const by = isPhysical ? (displayInfoRef.current.boundsY || 0) : 0;

    const scaleX = (v) => (v - bx * dpr) / dpr;
    const scaleY = (v) => (v - by * dpr) / dpr;

    const rawX = data.x != null ? Number(data.x) : null;
    const rawY = data.y != null ? Number(data.y) : null;
    const x = rawX != null && !Number.isNaN(rawX) ? scaleX(rawX) : window.innerWidth / 2;
    const y = rawY != null && !Number.isNaN(rawY) ? scaleY(rawY) : window.innerHeight / 2;

    const w = data.w ? Number(data.w) / dpr : 0;
    const h = data.h ? Number(data.h) / dpr : 0;

    const from_x = data.from_x != null ? scaleX(Number(data.from_x)) : null;
    const from_y = data.from_y != null ? scaleY(Number(data.from_y)) : null;
    const to_x = data.to_x != null ? scaleX(Number(data.to_x)) : null;
    const to_y = data.to_y != null ? scaleY(Number(data.to_y)) : null;

    return { x, y, w, h, from_x, from_y, to_x, to_y };
  };

  const handleDrawEvent = (data) => {
    const actIn = (data.action || 'circle').toLowerCase().trim();
    const actionAliasMap = {
      ring: 'circle',
      oval: 'circle',
      ellipse: 'circle',
      rect: 'box',
      square: 'box',
      frame: 'box',
      point: 'arrow',
      pointer: 'arrow',
      indicator: 'arrow',
      underline: 'highlight',
      mark: 'highlight',
      marker: 'highlight',
      note: 'bubble',
      caption: 'bubble',
      tooltip: 'bubble',
      whiteboard: 'teach',
      board: 'teach',
      plain_board: 'teach',
      grid_board: 'teach',
      lined_board: 'teach',
      transparent_board: 'teach',
      blackboard: 'teach',
      chart: 'teach',
      flowchart: 'teach',
      graph: 'teach',
      diagram: 'sketch',
      draw: 'sketch',
      explain: 'teach',
      annotate: 'circle',
    };
    const rawAction = actionAliasMap[actIn] || actIn;
    const code = String(data.code || '').trim();
    const duration = Number(data.duration) || 8.0;
    const tone = resolveTone(data.color || 'coral');
    const seed = Date.now() % 1000;

    window.livekitBridge?.raiseOverlay?.();

    if (rawAction === 'solar_system') {
      globalPausedRef.current = false;
      const m = mapCoords(data);
      spawnSolarSystemIllustration(m.x, m.y, Math.max(duration, 25.0));
      return;
    }

    if (rawAction === 'teach' || rawAction === 'paper_board') {
      globalPausedRef.current = false;
      if (Array.isArray(data.annotations)) {
        data.annotations.forEach((ann) => handleDrawEvent(ann));
      }
      if (code) {
        let inferredBoard = data.board;
        if (!inferredBoard) {
          if (actIn === 'plain_board') inferredBoard = 'plain';
          else if (actIn === 'grid_board') inferredBoard = 'grid';
          else if (actIn === 'lined_board') inferredBoard = 'lined';
          else if (actIn === 'transparent_board') inferredBoard = 'transparent';
          else inferredBoard = 'grid';
        }
        const bStyle = String(inferredBoard).toLowerCase().trim();
        if (bStyle === 'transparent' || bStyle === 'sky' || bStyle === 'overlay' || bStyle === 'none') {
          addItem({
            type: 'clicky_transparent',
            code,
            replaceBoards: true,
            waitForAudio: data.wait_for_audio !== false,
            duration: Math.max(duration, 24.0),
          });
          return;
        }
        addItem({
          type: 'paper_board',
          title: data.title || data.label || 'Friday Whiteboard',
          board: bStyle === 'paper' ? 'plain' : bStyle,
          dock: data.dock || (Array.isArray(data.annotations) && data.annotations.length > 0 ? 'right' : 'center'),
          size: data.size || 'auto',
          code,
          waitForAudio: data.wait_for_audio !== false,
          chips: Array.isArray(data.chips) ? data.chips : [],
          pinned: Boolean(data.pinned),
          duration: Math.max(duration, 45.0),
        });
      }
      return;
    }

    if (rawAction === 'board_edit') {
      globalPausedRef.current = false;
      const apis = Array.from(boardApisRef.current.values());
      const activeApi = apis[apis.length - 1];
      if (activeApi) {
        activeApi.applyEdit(code, data.edit_op || null);
      } else if (code) {
        addItem({
          type: 'paper_board',
          title: data.title || data.label || 'Friday Whiteboard',
          board: data.board || 'plain',
          dock: data.dock || 'center',
          size: data.size || 'auto',
          code,
          chips: Array.isArray(data.chips) ? data.chips : [],
          duration: Math.max(duration, 45.0),
        });
      }
      return;
    }

    if (rawAction === 'sketch' && code) {
      globalPausedRef.current = false;
      if (data.board && ['paper', 'grid', 'lined'].includes(String(data.board).toLowerCase())) {
        addItem({
          type: 'paper_board',
          title: data.title || data.label || 'Friday Sketch',
          board: String(data.board).toLowerCase() === 'paper' ? 'grid' : String(data.board).toLowerCase(),
          dock: data.dock || 'center',
          code,
          chips: Array.isArray(data.chips) ? data.chips : [],
          duration: Math.max(duration, 35.0),
        });
        return;
      }
      const hasClickyDSL = /\b(box|rect|square|graph|timeline|curve|line|poly|ellipse|text|say|step|dot|arrow|circle|highlight)\s*\(/i.test(code);
      if (hasClickyDSL && window.ClickyDraw && window.ClickyDraw.live) {
        addItem({
          type: 'clicky_transparent',
          code,
          replaceBoards: true,
          waitForAudio: data.wait_for_audio !== false,
          duration: Math.max(duration, 20.0),
        });
        return;
      }
      const parsed = parseSimpleOverlayStatements(code, Math.max(duration, 12.0));
      if (parsed.length > 0) {
        parsed.forEach((p) => addItem(p));
        return;
      }
    }

    const { x, y, w, h, from_x, from_y, to_x, to_y } = mapCoords(data);
    const anchorMode = data.anchor_mode || 'center';

    if (rawAction === 'sketch') {
      // Fallback when action='sketch'/'draw' arrived without a ClickyDraw script
      const cx = anchorMode === 'topleft' && w ? x + w / 2 : x;
      const cy = anchorMode === 'topleft' && h ? y + h / 2 : y;
      const r = Math.min(160, Math.max(42, Math.max(w || 0, h || 0) / 2));
      const lbl = clampLabelPos(cx, cy - r, cy + r);
      addItem({
        type: 'path',
        path: createHandCirclePath(cx, cy, r, seed),
        color: tone,
        duration: Math.max(duration, 12.0),
        label: data.label || data.text || '',
        labelX: lbl.x,
        labelY: lbl.y,
        fill: false,
      });
      return;
    }

    if (rawAction === 'guide' || rawAction === 'callout') {
      const cx = anchorMode === 'topleft' && w ? x + w / 2 : x;
      const cy = anchorMode === 'topleft' && h ? y + h / 2 : y;
      const useEllipse = w && h && w / Math.max(1, h) > 1.75;
      const rx = w ? Math.min(260, Math.max(36, w / 2 + 16)) : 58;
      const ry = h ? Math.min(180, Math.max(28, h / 2 + 12)) : 58;
      const r = useEllipse ? ry : Math.min(160, Math.max(30, Math.max(rx, ry)));
      const pathStr = useEllipse
        ? createHandEllipsePath(cx, cy, rx, ry, seed)
        : createHandCirclePath(cx, cy, r, seed);
      addItem({
        type: 'path',
        path: pathStr,
        color: tone,
        duration: Math.max(duration, 12.0),
        label: '',
        labelX: cx,
        labelY: clampLabelPos(cx, cy - r, cy + r).y,
        fill: false,
      });
      const bubbleMsg = data.note || data.text || data.label;
      if (bubbleMsg) {
        const placeBelow = cy < 155;
        addItem({
          type: 'bubble',
          x: Math.min((window.innerWidth || 1440) - 380, Math.max(20, cx - 28)),
          y: Math.min((window.innerHeight || 900) - 80, Math.max(54, placeBelow ? cy + ry + 18 : cy - ry - 14)),
          below: placeBelow,
          text: bubbleMsg,
          color: tone,
          duration: Math.max(duration, 12.0),
        });
      }
      return;
    }

    if (rawAction === 'click' || rawAction === 'double_click' || rawAction === 'right_click') {
      addItem({
        type: 'click_ripple',
        action: rawAction,
        x,
        y,
        color: tone,
        label: data.label || (rawAction === 'double_click' ? 'Double Click' : rawAction === 'right_click' ? 'Right Click' : 'Click'),
        duration: Math.min(duration, 1.5),
      });
      return;
    }

    if (rawAction === 'type' || rawAction === 'hotkey') {
      addItem({
        type: 'action_toast',
        action: rawAction,
        color: tone,
        label: rawAction === 'hotkey' ? `Shortcut: ${data.label || data.text || ''}` : `Typing: ${data.label || data.text || ''}`,
        duration: Math.min(duration, 1.8),
      });
      return;
    }

    if (rawAction === 'circle') {
      const cx = anchorMode === 'topleft' && w ? x + w / 2 : x;
      const cy = anchorMode === 'topleft' && h ? y + h / 2 : y;
      const useEllipse = w && h && w / Math.max(1, h) > 1.75;
      const rx = w ? Math.min(260, Math.max(36, w / 2 + 16)) : 58;
      const ry = h ? Math.min(180, Math.max(28, h / 2 + 12)) : 58;
      const r = useEllipse ? ry : Math.min(160, Math.max(30, Math.max(rx, ry)));
      const pathStr = useEllipse
        ? createHandEllipsePath(cx, cy, rx, ry, seed)
        : createHandCirclePath(cx, cy, r, seed);
      const lbl = clampLabelPos(cx, cy - r, cy + r);
      addItem({
        type: 'path',
        path: pathStr,
        color: tone,
        duration,
        label: data.label || '',
        labelX: lbl.x,
        labelY: lbl.y,
        fill: false,
      });
      return;
    }

    if (rawAction === 'highlight') {
      const bw = Math.max(64, w || 220);
      const bh = Math.max(20, h || 28);
      const bx = anchorMode === 'center' ? x - bw / 2 : x;
      const by = anchorMode === 'center' ? y - bh / 2 : y;
      addItem({
        type: 'marker_highlight',
        x: Math.max(8, bx - 4),
        y: Math.max(8, by - 2),
        w: bw + 8,
        h: bh + 4,
        color: tone,
        label: data.label || '',
        duration: Math.max(duration, 16.0),
      });
      return;
    }

    if (rawAction === 'box') {
      const bw = Math.max(48, w || 140);
      const bh = Math.max(32, h || 52);
      const bx = anchorMode === 'center' ? x - bw / 2 : x;
      const by = anchorMode === 'center' ? y - bh / 2 : y;
      const lbl = clampLabelPos(bx + bw / 2, by, by + bh);
      addItem({
        type: 'path',
        path: createHandBoxPath(bx, by, bw, bh, seed),
        color: tone,
        duration,
        label: data.label || '',
        labelX: lbl.x,
        labelY: lbl.y,
        fill: rawAction === 'highlight',
      });
      return;
    }

    if (rawAction === 'arrow') {
      const tx = to_x != null ? to_x : x;
      const ty = to_y != null ? to_y : y;
      const fx = from_x != null ? from_x : Math.max(40, tx - 110);
      const fy = from_y != null ? from_y : Math.max(70, ty - 85);
      const { path, headPath, cx, cy } = createHandArrow(fx, fy, tx, ty);
      const lbl = clampLabelPos(cx, cy, cy + 36);
      addItem({
        type: 'path',
        path,
        headPath,
        color: tone,
        duration,
        label: data.label || '',
        labelX: lbl.x,
        labelY: lbl.y,
        fill: false,
      });
      return;
    }

    if (rawAction === 'laser') {
      addItem({
        type: 'laser',
        x,
        y,
        color: tone,
        duration: Math.min(duration, 6.0),
      });
      return;
    }

    if (rawAction === 'bubble') {
      const placeBelow = y < 145;
      addItem({
        type: 'bubble',
        x: Math.min((window.innerWidth || 1440) - 380, Math.max(20, x - 28)),
        y: Math.min((window.innerHeight || 900) - 80, Math.max(54, y)),
        below: placeBelow,
        text: data.text || data.label || 'Look here',
        color: tone,
        duration,
      });
      return;
    }

    // Ultimate safety fallback so unrecognized draw actions still render visible ink
    addItem({
      type: 'path',
      path: createHandCirclePath(x, y, Math.max(42, Math.min(120, (w || 96) / 2)), seed),
      color: tone,
      duration,
      label: data.label || data.text || '',
      labelX: x,
      labelY: clampLabelPos(x, y - 48, y + 48).y,
      fill: false,
    });
  };

  const spawnSolarSystemIllustration = (userX, userY, duration = 35.0) => {
    const cx = userX > 120 && userX < window.innerWidth - 120 ? userX : window.innerWidth / 2;
    const cy = userY > 120 && userY < window.innerHeight - 120 ? userY : window.innerHeight / 2;
    const scale = Math.min(1, Math.min(window.innerWidth, window.innerHeight) / 900);

    addItem({
      type: 'path',
      path: createHandCirclePath(cx, cy, 48 * scale, 1),
      color: TONES.sun,
      duration,
      label: '☀️ Sun (Center)',
      labelX: cx,
      labelY: cy - 62 * scale,
      fill: true,
    });
    addItem({
      type: 'path',
      path: createHandCirclePath(cx, cy, 95 * scale, 2),
      color: '#4B5563',
      duration,
      strokeWidth: 2.5,
    });
    addItem({
      type: 'path',
      path: createHandCirclePath(cx + 72 * scale, cy - 60 * scale, 9 * scale, 3),
      color: TONES.butter,
      duration,
      label: 'Mercury',
      labelX: cx + 72 * scale,
      labelY: cy - 76 * scale,
      fill: true,
    });
    addItem({
      type: 'path',
      path: createHandCirclePath(cx, cy, 155 * scale, 4),
      color: '#4B5563',
      duration,
      strokeWidth: 2.5,
    });
    addItem({
      type: 'path',
      path: createHandCirclePath(cx - 130 * scale, cy - 82 * scale, 14 * scale, 5),
      color: TONES.coral,
      duration,
      label: 'Venus',
      labelX: cx - 130 * scale,
      labelY: cy - 102 * scale,
      fill: true,
    });
    addItem({
      type: 'path',
      path: createHandCirclePath(cx, cy, 225 * scale, 6),
      color: TONES.blue,
      duration,
      strokeWidth: 2.5,
    });
    addItem({
      type: 'path',
      path: createHandCirclePath(cx + 158 * scale, cy + 160 * scale, 18 * scale, 7),
      color: TONES.blue,
      duration,
      label: '🌍 Earth (1 Yr Orbit)',
      labelX: cx + 158 * scale,
      labelY: cy + 195 * scale,
      fill: true,
    });
    addItem({
      type: 'path',
      path: createHandCirclePath(cx, cy, 300 * scale, 8),
      color: '#4B5563',
      duration,
      strokeWidth: 2.5,
    });
    addItem({
      type: 'path',
      path: createHandCirclePath(cx - 235 * scale, cy + 185 * scale, 28 * scale, 9),
      color: TONES.orange,
      duration,
      label: '♃ Jupiter',
      labelX: cx - 235 * scale,
      labelY: cy + 230 * scale,
      fill: true,
    });
    const { path, headPath } = createHandArrow(cx, cy - 225 * scale, cx - 68 * scale, cy - 218 * scale);
    addItem({
      type: 'path',
      path,
      headPath,
      color: TONES.mint,
      duration,
      label: 'Orbital Revolution',
      labelX: cx - 34 * scale,
      labelY: cy - 242 * scale,
    });
  };

  const parseSimpleOverlayStatements = (codeText, duration) => {
    const list = [];
    const lines = codeText.split(';');
    lines.forEach((line, idx) => {
      const l = line.trim();
      if (!l) return;
      const circleMatch = l.match(/circle\s*\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:,\s*(\{.*?\}))?\s*\)/i);
      if (circleMatch) {
        const cx = Number(circleMatch[1]);
        const cy = Number(circleMatch[2]);
        const r = Number(circleMatch[3]);
        const optsStr = circleMatch[4] || '';
        const colorMatch = optsStr.match(/(?:color|fill|tone)\s*:\s*['"]?([a-zA-Z0-9#]+)['"]?/i);
        const labelMatch = optsStr.match(/label\s*:\s*['"](.*?)['"]/i);
        list.push({
          type: 'path',
          path: createHandCirclePath(cx, cy, r, idx + 1),
          color: resolveTone(colorMatch ? colorMatch[1] : 'coral'),
          duration,
          label: labelMatch ? labelMatch[1] : '',
          labelX: cx,
          labelY: Math.max(72, cy - r - 12),
          fill: /fill\s*:/i.test(optsStr),
        });
        return;
      }
      const boxMatch = l.match(/(?:box|rect)\s*\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:,\s*(\{.*?\}))?\s*\)/i);
      if (boxMatch) {
        const bx = Number(boxMatch[1]);
        const by = Number(boxMatch[2]);
        const bw = Number(boxMatch[3]);
        const bh = Number(boxMatch[4]);
        const optsStr = boxMatch[5] || '';
        const colorMatch = optsStr.match(/(?:color|fill|tone)\s*:\s*['"]?([a-zA-Z0-9#]+)['"]?/i);
        const labelMatch = optsStr.match(/label\s*:\s*['"](.*?)['"]/i);
        list.push({
          type: 'path',
          path: createHandBoxPath(bx, by, bw, bh, idx + 2),
          color: resolveTone(colorMatch ? colorMatch[1] : 'sky'),
          duration,
          label: labelMatch ? labelMatch[1] : '',
          labelX: bx + bw / 2,
          labelY: Math.max(72, by - 10),
          fill: /fill\s*:/i.test(optsStr),
        });
        return;
      }
      const arrowMatch = l.match(/arrow\s*\(\s*\[\[\s*([\d.]+)\s*,\s*([\d.]+)\s*\]\s*,\s*\[\s*([\d.]+)\s*,\s*([\d.]+)\s*\]\]/i);
      if (arrowMatch) {
        const { path, headPath, cx, cy } = createHandArrow(
          Number(arrowMatch[1]),
          Number(arrowMatch[2]),
          Number(arrowMatch[3]),
          Number(arrowMatch[4])
        );
        const labelMatch = l.match(/label\s*:\s*['"](.*?)['"]/i);
        list.push({
          type: 'path',
          path,
          headPath,
          color: TONES.mint,
          duration,
          label: labelMatch ? labelMatch[1] : '',
          labelX: cx,
          labelY: Math.max(72, cy - 12),
          fill: false,
        });
      }
    });
    return list;
  };

  return (
    <div className="screen-overlay-root">
      {/* GPU-tracked Stylus Pen Cursor */}
      <div
        ref={cursorRef}
        className={`drawing-pen-cursor ${cursorVisible ? 'visible' : ''}`}
      >
        <div className="pen-stylus-inner">
          <svg width="36" height="36" viewBox="0 0 34 34" fill="none">
            <path
              d="M4 30L9 21L23 7C24.5 5.5 27 5.5 28.5 7C30 8.5 30 11 28.5 12.5L14.5 26.5L4 30Z"
              fill="#151518"
              stroke="#FFFFFF"
              strokeWidth="2"
            />
            <path d="M4 30L9 26L8 25L4 30Z" fill={cursorColor} />
            <circle cx="4" cy="30" r="3" fill={cursorColor} />
          </svg>
          <div
            className="pen-tip-glow"
            style={{
              background: cursorColor,
              boxShadow: `0 0 12px ${cursorColor}`,
            }}
          />
        </div>
      </div>

      {/* SVG Layer */}
      <svg className="overlay-draw-layer">
        {items.map((item) => {
          if (item.type !== 'path') return null;
          const shouldStart = activePathId === item.id || completedIds.has(item.id);
          return (
            <AnimatedPathItem
              key={item.id}
              item={item}
              shouldStart={shouldStart}
              cursorRef={cursorRef}
              setCursorVisible={setCursorVisible}
              setCursorColor={setCursorColor}
              getPaused={() => globalPausedRef.current}
              onDone={handlePathDone}
            />
          );
        })}
      </svg>

      {/* Cream Paper Boards, Transparent Sketches, Marker Highlights, Bubbles & Lasers */}
      {items.map((item) => {
        if (item.type === 'paper_board') {
          return (
            <TeacherPaperBoard
              key={item.id}
              item={item}
              onClose={(bid) => removeItemById(bid)}
              onPinChange={(bid, isPin) => {
                if (isPin) {
                  pinnedIdsRef.current.add(bid);
                } else {
                  pinnedIdsRef.current.delete(bid);
                  scheduleBoardExpiry(bid, 8.0);
                }
              }}
              onChipClick={(chipPrompt) => {
                const ws = wsRef.current;
                if (ws && ws.readyState === WebSocket.OPEN) {
                  ws.send(JSON.stringify({ type: 'ui_action', action: 'user_text', text: chipPrompt }));
                }
              }}
              cursorRef={cursorRef}
              setCursorVisible={setCursorVisible}
              setCursorColor={setCursorColor}
              isAudioActive={() => audioActiveRef.current}
              onRegisterBoardApi={(bid, api) => {
                if (api) boardApisRef.current.set(bid, api);
                else boardApisRef.current.delete(bid);
              }}
            />
          );
        }
        if (item.type === 'marker_highlight') {
          return (
            <div
              key={item.id}
              className={`overlay-item marker-highlight-strip ${item.fading ? 'fading' : ''}`}
              style={{
                left: item.x,
                top: item.y,
                width: item.w,
                height: item.h,
                backgroundColor: item.color || TONES.butter,
                opacity: 0.34,
              }}
              title={item.label || undefined}
            />
          );
        }
        if (item.type === 'clicky_transparent') {
          return (
            <ClickyScriptTransparentLayer
              key={item.id}
              item={item}
              onFallback={handleClickyFallback}
              cursorRef={cursorRef}
              setCursorVisible={setCursorVisible}
              setCursorColor={setCursorColor}
              getPaused={() => globalPausedRef.current}
              isAudioActive={() => audioActiveRef.current}
              onRegisterBoardApi={(bid, api) => {
                if (api) boardApisRef.current.set(bid, api);
                else boardApisRef.current.delete(bid);
              }}
            />
          );
        }
        if (item.type === 'laser') {
          return (
            <div
              key={item.id}
              className={`overlay-item laser-point ${item.fading ? 'fading' : ''}`}
              style={{ left: item.x, top: item.y }}
            >
              <div
                className="laser-core"
                style={{
                  background: item.color,
                  boxShadow: `0 0 14px ${item.color}`,
                }}
              />
              <div className="laser-ring" style={{ borderColor: item.color }} />
            </div>
          );
        }
        if (item.type === 'click_ripple') {
          return (
            <div
              key={item.id}
              className={`overlay-item click-ripple-wrap ${item.fading ? 'fading' : ''}`}
              style={{ left: item.x, top: item.y }}
            >
              <div className="click-ripple-ring" style={{ borderColor: item.color }} />
              <div className="click-ripple-ring ring-2" style={{ borderColor: item.color }} />
              <div className="click-ripple-dot" style={{ background: item.color, boxShadow: `0 0 12px ${item.color}` }} />
              {item.label && <span className="click-ripple-tag">{item.label}</span>}
            </div>
          );
        }
        if (item.type === 'action_toast') {
          return (
            <div
              key={item.id}
              className={`overlay-item action-toast-pill ${item.fading ? 'fading' : ''}`}
            >
              <span className="action-toast-dot" style={{ background: item.color }} />
              <span>{item.label}</span>
            </div>
          );
        }
        if (item.type === 'bubble') {
          return (
            <div
              key={item.id}
              className={`overlay-item clicky-bubble ${item.below ? 'below' : ''} ${item.fading ? 'fading' : ''}`}
              style={{ left: item.x, top: item.y, borderLeftColor: item.color || TONES.mint }}
            >
              <p className="clicky-bubble-text">{item.text}</p>
              <div className="clicky-bubble-tail" />
            </div>
          );
        }
        return null;
      })}
    </div>
  );
}
