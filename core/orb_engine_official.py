import math
from typing import Dict, Any, List, Tuple

# Official Thinking Orbs (Jakub Antalik) Engine in Python

def U(n: float, s: float, t: float) -> float:
    return n + (s - n) * t

def nt(n: float) -> float:
    return n - math.floor(n)

def O(n: float, s: float) -> float:
    t = math.sin(n * 12.9898 + s * 78.233) * 43758.5453
    return t - math.floor(t)

def G(n: float, s: float) -> float:
    t, r = math.floor(n), math.floor(s)
    a, o = n - t, s - r
    a = a * a * (3.0 - 2.0 * a)
    o = o * o * (3.0 - 2.0 * o)
    c = O(t, r)
    M = O(t + 1, r)
    h = O(t, r + 1)
    m = O(t + 1, r + 1)
    return c + (M - c) * a + (h - c) * o + (c - M - h + m) * a * o

def J(n: float, s: float) -> List[float]:
    t = math.pi * (3.0 - math.sqrt(5.0))
    r = 1.0 - 2.0 * (n + 0.5) / s
    a = math.sqrt(max(0.0, 1.0 - r * r))
    o = n * t
    return [a * math.cos(o), r, a * math.sin(o)]

def lt(n: float, s: float) -> float:
    return math.atan2(math.sin(n - s), math.cos(n - s))

def T(n: float, s: float, t: float, r: float, a: float):
    o, c = math.sin(s), math.cos(s)
    M, h = math.sin(n), math.cos(n)
    def proj(m: float, R: float, p: float):
        e = m * h + p * M
        l = -m * M + p * h
        D = R * c - l * o
        w = R * o + l * c
        return [t + e * a, r - D * a, w]
    return proj

def radius_scale(n: float, s: float) -> float:
    return (n / 300.0) ** s

def finalize_frame(dots: list, lines: list, r_min: float = 0.3):
    clean_dots = []
    for d in dots:
        a = d.get("a", 1.0)
        if a >= 0.02:
            d["r"] = max(r_min, d["r"])
            clean_dots.append(d)
    clean_dots.sort(key=lambda item: item["z"])
    clean_lines = [l for l in lines if l.get("a", 1.0) >= 0.02]
    return {"dots": clean_dots, "lines": clean_lines}

# 1. ORBITS (working)
def frame_orbits(n: float, s: float, t: dict):
    r, a = n / 2.0, n / 2.0
    o = n / 2.0 * 0.82
    c = T(s * 0.12, 0.3, r, a, 1.0)
    M = radius_scale(n, t.get("rsPow", 0.6))
    dots = []
    m = t.get("orbitN", 12)
    R = t.get("ghostN", 40)
    p = t.get("particles", 3)
    
    for e in range(m):
        l, D, w = O(e, 1.7), O(e, 5.2), O(e, 8.9)
        i = o * (0.45 + 0.52 * l)
        u = l * 2.0 * math.pi
        g = math.acos(2.0 * D - 1.0)
        b = math.sin(g) * math.cos(u)
        f = math.cos(g)
        P = math.sin(g) * math.sin(u)
        y = -f
        x = b
        d = 0.0
        v = max(1e-6, math.sqrt(y * y + x * x))
        y /= v
        x /= v
        I = f * d - P * x
        S = P * y - b * d
        z = b * x - f * y
        B = (0.25 + 0.55 * w) * (1.0 if w > 0.5 else -1.0)
        
        for E_i in range(R):
            N = E_i / R * 2.0 * math.pi
            k, L_y, F = c((y * math.cos(N) + I * math.sin(N)) * i, (x * math.cos(N) + S * math.sin(N)) * i, (d * math.cos(N) + z * math.sin(N)) * i)
            C = (F / i + 1.0) / 2.0
            dots.append({"x": k, "y": L_y, "z": F, "r": t.get("ghostR", 0.9) * M, "white": 0.72, "a": t.get("ghostA", 0.5) * (0.4 + 0.6 * C)})
            
        for E_i in range(p):
            N = s * B + E_i / p * 2.0 * math.pi + D * 6.0
            k, L_y, F = c((y * math.cos(N) + I * math.sin(N)) * i, (x * math.cos(N) + S * math.sin(N)) * i, (d * math.cos(N) + z * math.sin(N)) * i)
            C = (F / i + 1.0) / 2.0
            dots.append({"x": k, "y": L_y, "z": F, "r": (t.get("partR", 1.2) + t.get("partRDepth", 1.6) * C) * M, "white": 0.3 - 0.22 * C, "a": 1.0})
            
    return finalize_frame(dots, [], t.get("rMin", 0.3))

# 2. GLOBE (searching)
def frame_globe(n: float, s: float, t: dict):
    a, o = n / 2.0, n / 2.0
    c = n / 2.0 * 0.82
    M = 0.4 + 0.06 * math.sin(s * 0.35)
    h = T(s * 0.5, M, a, o, c)
    m = s * (0.5 + (1.7 - 0.5) * t.get("scanMul", 1.0))
    R = radius_scale(n, t.get("rsPow", 0.6))
    p = t.get("dimBase", 1.0)
    dots = []
    l = t.get("latRings", 17)
    D = t.get("lonDensity", 44)
    
    for w in range(l + 1):
        i = -math.pi / 2.0 + (w / l) * math.pi
        u = math.cos(i)
        g = math.sin(i)
        b = max(1, round(abs(u) * D))
        for f in range(b):
            P = (f / b) * 2.0 * math.pi
            y, x, d = h(u * math.cos(P), g, u * math.sin(P))
            v = (d + 1.0) / 2.0
            I = lt(P + s * 0.5, m)
            S = math.exp(-(I * I) / 0.18) * max(0.0, d)
            dots.append({
                "x": y, "y": x, "z": d,
                "r": (t.get("rBase", 0.6) + t.get("rDepth", 1.7) * v + t.get("rBoost", 1.0) * S) * R,
                "white": t.get("inkFar", 0.62) - t.get("inkSpan", 0.54) * v,
                "a": p + (1.0 - p) * min(1.0, S)
            })
    return finalize_frame(dots, [], t.get("rMin", 0.3))

# 3. WAVE (listening)
def frame_wave(n: float, s: float, t: dict):
    r, a = n / 2.0, n / 2.0
    o = n / 2.0 * 0.874
    c = T(s * 0.18, 0.38, r, a, 1.0)
    M = radius_scale(n, t.get("rsPow", 0.6))
    dots = []
    m = t.get("rings", 15)
    R = t.get("lonDensity", 40)
    
    for p in range(m + 1):
        e = -math.pi / 2.0 + (p / m) * math.pi
        l, D = math.cos(e), math.sin(e)
        w = 0.62 * math.sin(s * 2.1 - p * 0.52) + 0.38 * math.sin(s * 1.27 + p * 0.83)
        i = o * (0.88 + 0.105 * w)
        u = max(1, round(abs(l) * R))
        for g in range(u):
            b = (g / u) * 2.0 * math.pi
            f, P, y = c(l * math.cos(b) * i, D * i, l * math.sin(b) * i)
            x = (y / o + 1.0) / 2.0
            d = max(0.0, w)
            dots.append({
                "x": f, "y": P, "z": y,
                "r": (t.get("rBase", 0.6) + t.get("rDepth", 1.7) * x) * (1.0 + 0.4 * d) * M,
                "white": 0.66 - 0.56 * x - 0.1 * d,
                "a": 1.0
            })
    return finalize_frame(dots, [], t.get("rMin", 0.3))

# 4. RING / RIBBON (breathing / speaking)
def frame_ring(n: float, s: float, t: dict):
    r, a = n / 2.0, n / 2.0
    o = n / 2.0 * 0.78
    c = t.get("spin", 1.0)
    M = 0.3
    h = T(s * 0.1 * c, M, r, a, 1.0)
    m = radius_scale(n, t.get("rsPow", 0.6))
    dots = []
    p = t.get("ghostN", 0)
    
    for z in range(p):
        B = J(z, p)
        E, N, k = h(B[0] * o, B[1] * o, B[2] * o)
        L = (k / o + 1.0) / 2.0
        dots.append({"x": E, "y": N, "z": k, "r": 0.8 * m, "white": 0.78, "a": 0.1 + 0.22 * L})
        
    e = s * 0.24 * c
    l = -M if t.get("faceOn", 0) else 0.55 + 0.3 * math.sin(s * 0.18) * c
    D = math.cos(e)
    w = 0.0
    i = math.sin(e)
    u = -i * math.sin(l)
    g = math.cos(l)
    b = D * math.sin(l)
    f = w * b - i * g
    P = i * u - D * b
    y = D * g - w * u
    x = 0.23 * t.get("wobMul", 1.0)
    d = o / (1.0 + 0.85 * x) if t.get("faceOn", 0) else o
    v = t.get("lanes", 5)
    I = t.get("segs", 88)
    S = max(1, round(v * t.get("bandMul", 1.0)))
    
    for z in range(S):
        B = (z - (S - 1) / 2.0) * 0.075
        E = abs(z - (S - 1) / 2.0) / max(1.0, (S - 1) / 2.0)
        for N in range(I):
            k = (N / I) * 2.0 * math.pi
            L_val = (0.16 * math.sin(k * 3.0 - s * 1.7 + z * 0.22) + 0.07 * math.sin(k * 5.0 + s * 1.1)) * t.get("wobMul", 1.0)
            F = 1.0 + L_val if t.get("faceOn", 0) else 1.0
            C = B if t.get("faceOn", 0) else B + L_val
            dollar = D * math.cos(k) + u * math.sin(k) + f * C
            j = w * math.cos(k) + g * math.sin(k) + P * C
            q = i * math.cos(k) + b * math.sin(k) + y * C
            W = math.sqrt(dollar * dollar + j * j + q * q)
            Y = d * F
            ht, Mt, X = h((dollar / W) * Y, (j / W) * Y, (q / W) * Y)
            K = (X / o + 1.0) / 2.0
            dots.append({
                "x": ht, "y": Mt, "z": X,
                "r": ((t.get("rBase", 1.1) + t.get("rDepth", 1.7) * K) * (1.0 - 0.25 * E)) * m,
                "white": 0.52 - 0.44 * K + 0.18 * E,
                "a": 0.4 + 0.6 * K
            })
    return finalize_frame(dots, [], t.get("rMin", 0.3))

# 5. RUBIK (solving)
def frame_rubik(n: float, s: float, t: dict):
    r, a = n / 2.0, n / 2.0
    o = n / 2.0 * 0.82
    c = T(s * 0.55, 0.35 + 0.1 * math.sin(s * 0.9), r, a, o)
    M = radius_scale(n, t.get("rsPow", 0.6))
    h = t.get("moveCount", 14)
    # Simple dynamic scrambling rotation
    dots = []
    e = t.get("latRings", 15)
    l = t.get("lonDensity", 40)
    for D in range(e + 1):
        w = -math.pi / 2.0 + (D / e) * math.pi
        i, u = math.cos(w), math.sin(w)
        g = max(1, round(abs(i) * l))
        for b in range(g):
            f = (b / g) * 2.0 * math.pi
            # Apply stepped quarter turns
            phase_rot = math.sin(s * 2.5 + D * 0.4)
            px = i * math.cos(f + phase_rot)
            py = u
            pz = i * math.sin(f + phase_rot)
            v, I, S = c(px, py, pz)
            z = (S + 1.0) / 2.0
            dots.append({
                "x": v, "y": I, "z": S,
                "r": (t.get("rBase", 0.6) + t.get("rDepth", 1.7) * z) * M,
                "white": t.get("inkFar", 0.62) - t.get("inkSpan", 0.54) * z,
                "a": 1.0
            })
    return finalize_frame(dots, [], t.get("rMin", 0.3))

# Presets mapping
PRESETS = {
    "breathing": {"mode": frame_ring, "speed": 3.24, "opts": {"lanes": 5, "segs": 44, "ghostN": 0, "faceOn": 1, "rBase": 1.05, "rDepth": 1.62, "rsPow": 0.6, "rMin": 0.3, "bandMul": 3.627, "wobMul": 0.368}},
    "speaking": {"mode": frame_ring, "speed": 3.78, "opts": {"lanes": 5, "segs": 44, "ghostN": 0, "faceOn": 1, "rBase": 1.1, "rDepth": 1.7, "rsPow": 0.6, "rMin": 0.3, "bandMul": 3.8, "wobMul": 0.5}},
    "listening": {"mode": frame_wave, "speed": 4.38, "opts": {"rings": 15, "lonDensity": 40, "rBase": 0.6, "rDepth": 1.7, "rsPow": 0.6, "rMin": 0.3}},
    "searching": {"mode": frame_globe, "speed": 2.01, "opts": {"latRings": 17, "lonDensity": 44, "rBase": 0.6, "rDepth": 1.7, "rBoost": 1.0, "inkFar": 0.62, "inkSpan": 0.54, "rsPow": 0.6, "rMin": 0.3, "scanMul": 4.08, "dimBase": 0.45}},
    "working": {"mode": frame_orbits, "speed": 1.88, "opts": {"orbitN": 12, "ghostN": 40, "ghostR": 0.9, "ghostA": 0.5, "particles": 3, "partR": 1.2, "partRDepth": 1.6, "rsPow": 0.6, "rMin": 0.3}},
    "solving": {"mode": frame_rubik, "speed": 1.82, "opts": {"latRings": 15, "lonDensity": 40, "moveCount": 14, "rBase": 0.6, "rDepth": 1.7, "rActive": 0.3, "inkFar": 0.62, "inkSpan": 0.54, "rsPow": 0.6, "rMin": 0.3}}
}

def render_official_frame(state: str, size: float, time_sec: float) -> dict:
    s = state.lower()
    if s not in PRESETS:
        s = "breathing"
    preset = PRESETS[s]
    w = preset["speed"]
    return preset["mode"](size, time_sec * w, preset["opts"])

if __name__ == "__main__":
    for st in ["breathing", "listening", "searching", "working", "solving"]:
        f = render_official_frame(st, 64, 1.0)
        print(f"State '{st}': dots={len(f['dots'])}, sample dot={f['dots'][0]}")
