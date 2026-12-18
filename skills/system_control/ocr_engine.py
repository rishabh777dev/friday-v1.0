"""
skills/system_control/ocr_engine.py
Fast Local Windows WinRT OCR Grounding Engine (~25-60ms offline).
Finds exact physical pixel bounds for screen text, PDF paragraphs, and UI labels
without waiting 10-25 seconds on cloud vision calls.
"""
import atexit
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
import ctypes
from ctypes import wintypes
from typing import Any, Dict, List, Optional, Tuple

import mss
from PIL import Image

log = logging.getLogger(__name__)

_BROWSER_EXES = frozenset({
    "chrome.exe", "msedge.exe", "opera.exe", "brave.exe",
    "firefox.exe", "vivaldi.exe", "arc.exe", "comet.exe",
})
_CHROME_ALLOW_KEYWORDS = (
    "tab", "address", "url", "omnibox", "bookmark", "reload",
    "refresh", "back button", "forward button", "new tab", "close tab",
    "extension", "devtools",
)
_TASKBAR_ALLOW_KEYWORDS = (
    "taskbar", "start menu", "start button", "system tray", "tray",
    "clock", "battery", "wifi", "notification",
)
_UI_FLUFF_WORDS = frozenset({
    "button", "btn", "link", "filter", "tab", "option", "checkbox",
    "radio", "toggle", "dropdown", "menu", "field", "input", "box",
    "pill", "chip", "card", "icon",
})
_RELATIONAL_CONSTRAINT_WORDS = frozenset({
    "after", "before", "under", "below", "above", "over", "between",
    "cheapest", "lowest", "highest", "earliest", "latest", "first", "last",
    "nearest", "next",
})


def _get_work_area_bottom() -> Optional[int]:
    """Returns bottom Y of the primary desktop work area (just above the Windows taskbar)."""
    try:
        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            return int(rect.bottom)
    except Exception:
        pass
    return None


def _get_active_ocr_context() -> Dict[str, Any]:
    """Returns active window rect, title, and exe name using Win32 physical bounds."""
    ctx: Dict[str, Any] = {"title": "", "exe": "", "rect": None}
    try:
        from skills.system_control.window_manager import get_active_window
        win = get_active_window() or {}
        ctx["exe"] = str(win.get("exe") or "").lower()
        ctx["title"] = str(win.get("title") or "")
    except Exception:
        pass
    try:
        from skills.system_control.input_engine import get_active_window_details
        details = get_active_window_details() or {}
        if details.get("rect"):
            ctx["rect"] = details["rect"]
        if not ctx["title"] and details.get("title"):
            ctx["title"] = str(details["title"])
    except Exception:
        pass
    return ctx


def _strip_ocr_ui_fluff(query: str) -> str:
    """Strips descriptive UI role words (e.g. 'BookMyShow link' -> 'BookMyShow')."""
    tokens = re.findall(r"[a-z0-9@._\-/]+", (query or "").lower())
    kept = [t for t in tokens if t not in _UI_FLUFF_WORDS]
    return " ".join(kept)


def _filter_ocr_lines_for_query(
    scan_lines: List[Dict[str, Any]],
    query: str,
    exclude_browser_chrome: bool = True,
    exclude_taskbar: bool = True,
) -> List[Dict[str, Any]]:
    """Filters out browser tab/URL chrome and Windows taskbar hits unless explicitly requested."""
    if not scan_lines:
        return scan_lines

    q_lower = (query or "").lower()
    win_ctx = _get_active_ocr_context()
    win_rect = win_ctx.get("rect")
    win_exe = win_ctx.get("exe", "")
    win_title = win_ctx.get("title", "")

    allow_chrome = any(k in q_lower for k in _CHROME_ALLOW_KEYWORDS)
    allow_taskbar = any(k in q_lower for k in _TASKBAR_ALLOW_KEYWORDS)

    chrome_cutoff_y: Optional[int] = None
    if (
        exclude_browser_chrome
        and not allow_chrome
        and win_exe in _BROWSER_EXES
        and win_rect
        and win_title != "Desktop"
    ):
        wt, wb = int(win_rect[1]), int(win_rect[3])
        if (wb - wt) > 360:
            # Tabs + URL bar sit in the top ~135 physical px of desktop browsers.
            chrome_cutoff_y = wt + 135

    work_bottom: Optional[int] = None
    if exclude_taskbar and not allow_taskbar:
        work_bottom = _get_work_area_bottom()

    if chrome_cutoff_y is None and work_bottom is None:
        return scan_lines

    filtered: List[Dict[str, Any]] = []
    for line in scan_lines:
        cy = int(line.get("cy") or (int(line.get("y", 0)) + int(line.get("h", 0)) // 2))
        if chrome_cutoff_y is not None and cy < chrome_cutoff_y:
            continue
        if work_bottom is not None and cy >= work_bottom:
            continue
        filtered.append(line)
    return filtered

_PS_OCR_WORKER = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$ocr = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $ocr) {
    [Console]::Out.WriteLine('{"ready":false,"error":"No Windows OCR language pack installed"}')
    exit 1
}
[Console]::Out.WriteLine('{"ready":true}')
[Console]::Out.Flush()
while ($line = [Console]::In.ReadLine()) {
    if ($line -eq 'QUIT') { break }
    if ([string]::IsNullOrWhiteSpace($line)) { continue }
    try {
        $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($line)) ([Windows.Storage.StorageFile])
        $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        try {
            $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
            $bmp = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
            try {
                $res = Await ($ocr.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
            } finally {
                if ($null -ne $bmp) { $bmp.Dispose() }
            }
        } finally {
            if ($null -ne $stream) { $stream.Dispose() }
        }
        $outLines = @()
        foreach ($l in $res.Lines) {
            $words = @()
            $minX = 999999; $minY = 999999; $maxX = 0; $maxY = 0
            foreach ($w in $l.Words) {
                $r = $w.BoundingRect
                $wx = [int][Math]::Round($r.X)
                $wy = [int][Math]::Round($r.Y)
                $ww = [int][Math]::Max(1, [Math]::Round($r.Width))
                $wh = [int][Math]::Max(1, [Math]::Round($r.Height))
                if ($wx -lt $minX) { $minX = $wx }
                if ($wy -lt $minY) { $minY = $wy }
                if (($wx + $ww) -gt $maxX) { $maxX = $wx + $ww }
                if (($wy + $wh) -gt $maxY) { $maxY = $wy + $wh }
                $words += @{ t = $w.Text; x = $wx; y = $wy; w = $ww; h = $wh }
            }
            if ($words.Count -gt 0) {
                $outLines += @{
                    text = $l.Text
                    x = [int]$minX
                    y = [int]$minY
                    w = [int]([Math]::Max(1, $maxX - $minX))
                    h = [int]([Math]::Max(1, $maxY - $minY))
                    words = $words
                }
            }
        }
        @{ ok = $true; lines = $outLines } | ConvertTo-Json -Compress -Depth 6
        [Console]::Out.Flush()
    } catch {
        @{ ok = $false; error = $_.Exception.Message } | ConvertTo-Json -Compress
        [Console]::Out.Flush()
    }
}
"""


class _WinRTOcrWorker:
    """Thread-safe persistent PowerShell WinRT OCR daemon (~25-60ms per screen)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._temp_dir = tempfile.mkdtemp(prefix="friday_ocr_")
        self._seq = 0

    def next_frame_path(self) -> str:
        with self._lock:
            self._seq += 1
            return os.path.join(self._temp_dir, f"frame_{self._seq % 16}.bmp")

    def _spawn(self) -> bool:
        self._terminate_locked()
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", _PS_OCR_WORKER],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
            )
            ready_line = proc.stdout.readline().strip() if proc.stdout else ""
            if not ready_line:
                self._proc = None
                try:
                    proc.kill()
                except Exception:
                    pass
                return False
            info = json.loads(ready_line)
            if not info.get("ready"):
                log.warning(f"[OCR] WinRT OCR unavailable: {info.get('error')}")
                try:
                    proc.kill()
                except Exception:
                    pass
                return False
            self._proc = proc
            log.info("[OCR] Persistent Windows WinRT OCR worker ready.")
            return True
        except Exception as e:
            log.debug(f"[OCR] Failed to spawn WinRT worker: {e}")
            self._proc = None
            return False

    def _terminate_locked(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.stdin and not self._proc.stdin.closed:
                    self._proc.stdin.write("QUIT\n")
                    self._proc.stdin.flush()
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None

    def ensure_ready(self) -> bool:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return True
            return self._spawn()

    def recognize_image_file(self, image_path: str) -> Dict[str, Any]:
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                if not self._spawn():
                    return {"ok": False, "lines": [], "error": "WinRT worker unavailable"}
            for attempt in range(2):
                try:
                    assert self._proc and self._proc.stdin and self._proc.stdout
                    self._proc.stdin.write(os.path.abspath(image_path) + "\n")
                    self._proc.stdin.flush()
                    line = self._proc.stdout.readline().strip()
                    if not line:
                        raise RuntimeError("Empty OCR worker response")
                    data = json.loads(line)
                    return data
                except Exception as e:
                    log.debug(f"[OCR] Worker read attempt {attempt + 1} failed: {e}")
                    if attempt == 0 and self._spawn():
                        continue
                    return {"ok": False, "lines": [], "error": str(e)}
            return {"ok": False, "lines": []}

    def shutdown(self) -> None:
        with self._lock:
            self._terminate_locked()


_WORKER = _WinRTOcrWorker()
atexit.register(_WORKER.shutdown)


def ensure_ocr_ready() -> bool:
    """Warms up the local Windows WinRT OCR engine (~350ms once, then ~30ms/call)."""
    return _WORKER.ensure_ready()


def _capture_to_file(
    region: Optional[Tuple[int, int, int, int]] = None,
    active_window_only: bool = False,
) -> Tuple[Optional[str], int, int, float]:
    """
    Captures screen/window into a fast uncompressed BMP and returns:
    (file_path, origin_x, origin_y, scale_factor).
    """
    with mss.mss() as sct:
        mon = sct.monitors[1]
        left = int(mon["left"])
        top = int(mon["top"])
        width = int(mon["width"])
        height = int(mon["height"])

        if region is not None:
            rx, ry, rw, rh = [int(v) for v in region]
            left = max(mon["left"], rx)
            top = max(mon["top"], ry)
            width = max(40, min(mon["width"] - (left - mon["left"]), rw))
            height = max(30, min(mon["height"] - (top - mon["top"]), rh))
        elif active_window_only:
            try:
                ctx = _get_active_ocr_context()
                rect = ctx.get("rect")
                if rect and ctx.get("title") != "Desktop":
                    rl, rt, rr, rb = [int(v) for v in rect]
                    rw = rr - rl
                    rh = rb - rt
                    if rw > 80 and rh > 60:
                        virt = sct.monitors[0]
                        vl = int(virt["left"])
                        vt = int(virt["top"])
                        vw = int(virt["width"])
                        vh = int(virt["height"])
                        left = max(vl, min(vl + vw - 40, rl))
                        top = max(vt, min(vt + vh - 30, rt))
                        width = max(40, min(vl + vw - left, rr - left))
                        height = max(30, min(vt + vh - top, rb - top))
            except Exception:
                pass

        grab = sct.grab({"left": left, "top": top, "width": width, "height": height})
        img = Image.frombytes("RGB", grab.size, grab.bgra, "raw", "BGRX")
        scale = 1.0
        # Slight upscale on narrow regions helps small PDF/WhatsApp UI fonts
        if width < 900 and height < 600:
            scale = 1.5
            img = img.resize((int(width * scale), int(height * scale)), Image.Resampling.BILINEAR)
        frame_path = _WORKER.next_frame_path()
        img.save(frame_path, format="BMP")
        return frame_path, left, top, scale


def recognize_pil_image(
    img: Image.Image,
    origin_x: int = 0,
    origin_y: int = 0,
    scale: float = 1.0,
) -> List[Dict[str, Any]]:
    """Runs WinRT OCR on an in-memory PIL image and maps word/line boxes to physical coords."""
    frame_path = _WORKER.next_frame_path()
    img.convert("RGB").save(frame_path, format="BMP")
    return _map_ocr_result(_WORKER.recognize_image_file(frame_path), origin_x, origin_y, scale)


def _map_ocr_result(
    raw: Dict[str, Any],
    origin_x: int,
    origin_y: int,
    scale: float,
) -> List[Dict[str, Any]]:
    if not raw.get("ok"):
        return []
    inv = 1.0 / max(0.1, scale)
    mapped: List[Dict[str, Any]] = []
    for ln in raw.get("lines") or []:
        lx = origin_x + int(round(ln["x"] * inv))
        ly = origin_y + int(round(ln["y"] * inv))
        lw = max(1, int(round(ln["w"] * inv)))
        lh = max(1, int(round(ln["h"] * inv)))
        words = []
        for w in ln.get("words") or []:
            wx = origin_x + int(round(w["x"] * inv))
            wy = origin_y + int(round(w["y"] * inv))
            ww = max(1, int(round(w["w"] * inv)))
            wh = max(1, int(round(w["h"] * inv)))
            words.append({"text": w["t"], "x": wx, "y": wy, "w": ww, "h": wh})
        mapped.append({
            "text": ln["text"],
            "x": lx,
            "y": ly,
            "w": lw,
            "h": lh,
            "cx": lx + lw // 2,
            "cy": ly + lh // 2,
            "words": words,
        })
    return mapped


def extract_text_boxes(
    region: Optional[Tuple[int, int, int, int]] = None,
    active_window_only: bool = False,
) -> List[Dict[str, Any]]:
    """Captures screen/region and returns physical-pixel line + word boxes in ~25-60ms."""
    t0 = time.perf_counter()
    path, ox, oy, scale = _capture_to_file(region=region, active_window_only=active_window_only)
    if not path:
        return []
    raw = _WORKER.recognize_image_file(path)
    lines = _map_ocr_result(raw, ox, oy, scale)
    log.debug(f"[OCR] Extracted {len(lines)} lines in {(time.perf_counter()-t0)*1000:.1f}ms")
    return lines


def _norm_tokens(s: str) -> List[str]:
    return [tok for tok in re.split(r"[^a-z0-9]+", (s or "").lower()) if tok]


def _match_line_query(
    lines: List[Dict[str, Any]],
    query: str,
) -> Optional[Dict[str, Any]]:
    """
    Matches `query` against OCR lines and extracts the exact word-span bounding box
    so single words, sidebar names, or multi-word phrases map accurately to physical pixels.
    """
    q_clean = re.sub(r"\s+", " ", (query or "").strip().lower())
    if not q_clean:
        return None
    q_tokens = _norm_tokens(q_clean)
    best: Optional[Tuple[float, Dict[str, Any]]] = None

    for ln in lines:
        ln_text = (ln.get("text") or "").strip()
        ln_low = ln_text.lower()
        words = ln.get("words") or []
        if not ln_text:
            continue

        # 1. Exact phrase substring match inside line
        if q_clean in ln_low:
            ratio = len(q_clean) / max(1, len(ln_low))
            score = 100.0 + (25.0 if q_clean == ln_low else ratio * 20.0)
            span_words = words
            if q_tokens and words:
                # Narrow to tightest contiguous word slice matching q_tokens
                w_norms = [("".join(_norm_tokens(w["text"])), w) for w in words]
                q_joined = "".join(q_tokens)
                best_slice = None
                for i in range(len(w_norms)):
                    if not w_norms[i][0]:
                        continue
                    # Skip leading unrelated words unless word[i] starts or matches first query token
                    if q_tokens[0] and not (w_norms[i][0].startswith(q_tokens[0]) or q_tokens[0].startswith(w_norms[i][0])):
                        continue
                    acc = ""
                    matched = []
                    for j in range(i, len(w_norms)):
                        acc += w_norms[j][0]
                        matched.append(w_norms[j][1])
                        if q_joined in acc and len(matched) <= len(q_tokens) + 2:
                            best_slice = matched
                            break
                    if best_slice:
                        break
                if best_slice:
                    span_words = best_slice
            box = _words_bbox(span_words, ln)
            box["matched_text"] = " ".join(w["text"] for w in span_words) if span_words else ln_text
            box["score"] = score
            if best is None or score > best[0]:
                best = (score, box)
            continue

        # 2. Token overlap fuzzy match for minor OCR typos (e.g. 'Reliability' -> 'æliability')
        if q_tokens and words:
            ln_toks = _norm_tokens(ln_low)
            hits = sum(
                1
                for qt in q_tokens
                if any(
                    qt == lt or (len(qt) >= 4 and len(lt) >= 4 and (qt in lt or lt in qt))
                    for lt in ln_toks
                )
            )
            if hits == 0:
                continue
            coverage = hits / max(1, len(q_tokens))
            # Require all tokens for 1-2 word queries (stops 'Date 17' matching '12/17'
            # or 'BookMyShow link' matching unrelated 'Book'), >=75% for longer queries.
            min_cov = 0.75 if len(q_tokens) >= 3 else 1.0
            if coverage < min_cov:
                continue
            matched_words = [
                w
                for w in words
                if any(
                    qt == wt or (len(qt) >= 4 and len(wt) >= 4 and (qt in wt or wt in qt))
                    for qt in q_tokens
                    for wt in _norm_tokens(w["text"])
                )
            ]
            span_words = matched_words or words
            box = _words_bbox(span_words, ln)
            box["matched_text"] = " ".join(w["text"] for w in span_words)
            score = 65.0 * coverage
            box["score"] = score
            if best is None or score > best[0]:
                best = (score, box)

    return best[1] if best else None


def _words_bbox(span_words: List[Dict[str, Any]], fallback_line: Dict[str, Any]) -> Dict[str, Any]:
    if not span_words:
        return {
            "found": True,
            "left": fallback_line["x"],
            "top": fallback_line["y"],
            "right": fallback_line["x"] + fallback_line["w"],
            "bottom": fallback_line["y"] + fallback_line["h"],
            "x": fallback_line["cx"],
            "y": fallback_line["cy"],
            "w": fallback_line["w"],
            "h": fallback_line["h"],
            "coord_space": "physical",
        }
    left = min(w["x"] for w in span_words)
    top = min(w["y"] for w in span_words)
    right = max(w["x"] + w["w"] for w in span_words)
    bottom = max(w["y"] + w["h"] for w in span_words)
    w_box = max(1, right - left)
    h_box = max(1, bottom - top)
    return {
        "found": True,
        "left": int(left),
        "top": int(top),
        "right": int(right),
        "bottom": int(bottom),
        "x": int(left + w_box // 2),
        "y": int(top + h_box // 2),
        "w": int(w_box),
        "h": int(h_box),
        "coord_space": "physical",
    }


def find_text_bounds(
    query: str,
    active_window_only: bool = True,
    lines: Optional[List[Dict[str, Any]]] = None,
    exclude_browser_chrome: bool = True,
    exclude_taskbar: bool = True,
) -> Optional[Dict[str, Any]]:
    """
    Finds physical screen coordinates (center + edges) of `query` using WinRT OCR,
    filtering out browser tab/URL chrome and the Windows taskbar unless requested.
    """
    scan_lines = lines if lines is not None else extract_text_boxes(active_window_only=active_window_only)
    if not scan_lines and active_window_only and lines is None:
        scan_lines = extract_text_boxes(active_window_only=False)

    filtered_lines = _filter_ocr_lines_for_query(
        scan_lines,
        query,
        exclude_browser_chrome=exclude_browser_chrome,
        exclude_taskbar=exclude_taskbar,
    )

    hit = _match_line_query(filtered_lines, query)
    if not hit:
        q_tokens = re.findall(r"[a-z0-9@._\-/]+", (query or "").lower())
        has_constraint = any(t in _RELATIONAL_CONSTRAINT_WORDS for t in q_tokens)
        stripped = _strip_ocr_ui_fluff(query)
        if not has_constraint and stripped and stripped != " ".join(q_tokens):
            fallback_hit = _match_line_query(filtered_lines, stripped)
            if fallback_hit and int(fallback_hit.get("score", 0)) >= 88:
                hit = fallback_hit

    if hit:
        log.info(f"⚡ [OCR] Found '{query}' -> '{hit.get('matched_text')}' at ({hit['x']}, {hit['y']})")
    return hit


def find_drag_span_bounds(
    start_query: str,
    end_query: str = "",
    active_window_only: bool = True,
    lines: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Locates start-to-end highlight/drag coordinates in ONE single OCR pass (~30ms).
    Returns {found, start_x, start_y, end_x, end_y, start_text, end_text, coord_space}.
    """
    scan_lines = lines if lines is not None else extract_text_boxes(active_window_only=active_window_only)
    start_hit = _match_line_query(scan_lines, start_query)
    if not start_hit and active_window_only and lines is None:
        scan_lines = extract_text_boxes(active_window_only=False)
        start_hit = _match_line_query(scan_lines, start_query)
    if not start_hit:
        return None

    if not end_query or end_query.strip().lower() == start_query.strip().lower():
        return {
            "found": True,
            "start_x": max(0, start_hit["left"] - 2),
            "start_y": start_hit["y"],
            "end_x": start_hit["right"] + 3,
            "end_y": start_hit["y"],
            "start_text": start_hit.get("matched_text", start_query),
            "end_text": start_hit.get("matched_text", start_query),
            "coord_space": "physical",
        }

    end_hit = _match_line_query(scan_lines, end_query)
    if not end_hit:
        return None
    return {
        "found": True,
        "start_x": max(0, start_hit["left"] - 2),
        "start_y": start_hit["y"],
        "end_x": end_hit["right"] + 3,
        "end_y": end_hit["y"],
        "start_text": start_hit.get("matched_text", start_query),
        "end_text": end_hit.get("matched_text", end_query),
        "coord_space": "physical",
    }


def get_screen_text_summary(max_lines: int = 35, active_window_only: bool = True) -> str:
    """Returns compact OCR text snapshot with physical center coordinates."""
    lines = extract_text_boxes(active_window_only=active_window_only)
    if not lines:
        return "(no readable text via OCR)"
    trimmed = lines[:max(1, max_lines)]
    return "\n".join(f"[{ln['cx']},{ln['cy']}] {ln['text']}" for ln in trimmed)
