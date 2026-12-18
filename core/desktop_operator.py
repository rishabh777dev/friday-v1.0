"""
core/desktop_operator.py
Skydive-Grade Proactive Autonomous Desktop & Guidance Operator.
Replaces slow turn-by-turn single-click ping-pong with a closed-loop workflow engine:
  Plan (Vision + WinRT OCR + UIA) -> Act (glide / click / drag / Ctrl+F / type) -> Verify (OCR / Decision 2)
Supports:
  - mode="action"   : Autonomous OS execution with instant physical mouse/Esc human takeover
  - mode="guidance" : Non-invasive glowing overlay callouts showing the user exactly where to click/drag
"""
import asyncio
import base64
import io
import json
import logging
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

_MAX_STEPS = 8


class HumanTakeoverRequested(RuntimeError):
    """Raised when user moves physical mouse away from cursor path or presses Escape."""


def _pil_to_b64_jpeg(img: Any, max_dim: int = 1280, quality: int = 78) -> str:
    from PIL import Image
    copy = img.copy()
    if max(copy.size) > max_dim:
        copy.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    if copy.mode != "RGB":
        copy = copy.convert("RGB")
    buf = io.BytesIO()
    copy.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _get_live_context_snapshot() -> Dict[str, Any]:
    from skills.system_control.window_manager import get_active_window, list_open_windows
    from skills.system_control.ocr_engine import extract_text_boxes
    active = get_active_window() or {}
    windows = [
        w for w in list_open_windows(include_minimized=True)
        if "friday dynamic island" not in (w.get("title") or "").lower()
    ]
    ocr_lines = extract_text_boxes(active_window_only=True)
    if not ocr_lines:
        ocr_lines = extract_text_boxes(active_window_only=False)
    compact_ocr = "\n".join(
        f"[{ln['cx']},{ln['cy']}] {ln['text']}" for ln in ocr_lines[:42]
    )
    return {
        "active": active,
        "windows": windows,
        "ocr_lines": ocr_lines,
        "ocr_text": compact_ocr,
    }


def _resolve_target_fast(
    target_query: str,
    ocr_lines: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """Checks fast local UIA (<35ms) and WinRT OCR (~30ms) before falling back to Vision."""
    q = (target_query or "").strip()
    if not q:
        return None
    try:
        from skills.system_control.uia_engine import find_element_bounds
        uia_hit = find_element_bounds(q)
        if uia_hit and uia_hit.get("found"):
            return uia_hit
    except Exception:
        pass
    try:
        from skills.system_control.ocr_engine import find_text_bounds
        ocr_hit = find_text_bounds(q, active_window_only=True, lines=ocr_lines)
        if ocr_hit and ocr_hit.get("found"):
            return ocr_hit
    except Exception:
        pass
    return None


async def _plan_next_desktop_steps(
    goal: str,
    mode: str,
    state: Dict[str, Any],
    history: List[str],
    screenshot_img: Any,
    scale_info: Optional[Tuple[int, int, int, int]] = None,
) -> Dict[str, Any]:
    """Asks fast multimodal Gemini planner for 1-3 concrete next steps based on live desktop state."""
    from core.vision.screen_engine import get_gemini_client, _ordered_vision_models, _record_model_failure
    from google.genai import types

    active = state.get("active") or {}
    win_str = f"{active.get('title', 'Desktop')} [{active.get('exe', '')}]"
    open_str = ", ".join(f"{w.get('title', '')[:32]}" for w in (state.get("windows") or [])[:10])
    history_str = "\n".join(f"- {h}" for h in history[-6:]) or "(none yet)"

    prompt = (
        f"You are FRIDAY's Skydive Desktop Planner. Operate the Windows PC autonomously in MODE='{mode}'.\n"
        f"USER GOAL: {goal}\n"
        f"ACTIVE WINDOW: {win_str}\n"
        f"OPEN WINDOWS: {open_str}\n"
        f"RECENT STEPS EXECUTED:\n{history_str}\n"
        f"LIVE OCR TEXT ON SCREEN [cx,cy]:\n{state.get('ocr_text') or '(none)'}\n\n"
        "RULES:\n"
        "1. Be proactive: plan 1 to 3 concrete steps we can safely chain RIGHT NOW before re-checking.\n"
        "   - To open an app: {\"action\": \"open_app\", \"target\": \"WhatsApp\"}.\n"
        "   - Inside chat/browser/PDF apps, prefer reliable keyboard search {\"action\": \"hotkey\", \"target\": \"ctrl+f\"} + "
        "{\"action\": \"type_text\", \"text\": \"Arnab\", \"press_enter\": true} when appropriate, or click_coords with exact normalized box_2d for buttons/dates/filters/showtimes, or click_text with exact visible label.\n"
        "   - WHENEVER you click a date pill (e.g. '18'), filter chip (e.g. 'English 3D'), showtime slot, dropdown, icon, or button visible in the screenshot, INCLUDE \"box_2d\": [ymin, xmin, ymax, xmax] in normalized 0..1000 screenshot coordinates (ymin,xmin,ymax,xmax). Never click browser tabs or the Windows taskbar clock unless asked.\n"
        "   - To highlight/select text on screen: {\"action\": \"drag_select\", \"start_text\": \"...\", \"end_text\": \"...\", "
        "\"from_coords\": [x1, y1], \"to_coords\": [x2, y2]} (always fill start_text/end_text accurately; fill coords if clearly readable).\n"
        "   - Available step actions: open_app, focus_window, click_text, double_click_text, right_click_text, click_coords, "
        "hover_text, drag_select, hotkey, type_text, scroll, wait.\n"
        "2. If MODE == 'guidance', you MUST set status='in_progress' and emit 1 concrete target step (click_text, drag_select, or hover_text) so FRIDAY draws the glowing circle/arrow/highlight overlay for the user — NEVER return status='completed' with actions=[] unless RECENT STEPS EXECUTED already contains a 'guided ...' step!\n"
        "3. If a step would SEND a message/email or DELETE files (not explicitly confirmed), set status='needs_user' and explain.\n"
        "4. In MODE == 'action', ONLY set status='completed' when RECENT STEPS EXECUTED and the CURRENT screenshot visually confirm the goal is done (or the target prices/showtimes/answers are clearly visible on screen — put exact visible facts, numbers, prices, and times in 'observed_answer').\n"
        "Return strict JSON ONLY (no markdown fences):\n"
        "{\"status\": \"in_progress|completed|needs_user|blocked\", "
        "\"narration\": \"short <=12 word live status\", "
        "\"summary\": \"truthful status note\", "
        "\"observed_answer\": \"exact visible prices/showtimes/facts read from screen if applicable\", "
        "\"actions\": [{\"action\": \"...\", \"target\": \"...\", \"text\": \"...\", "
        "\"box_2d\": [ymin, xmin, ymax, xmax], \"start_text\": \"...\", \"end_text\": \"...\", "
        "\"coords\": [x, y], \"from_coords\": [x1, y1], \"to_coords\": [x2, y2], "
        "\"direction\": \"down|up\", \"amount\": 4, \"press_enter\": false, \"seconds\": 0.5}]}"
    )

    buf = io.BytesIO()
    preview = screenshot_img.copy()
    preview.thumbnail((1440, 1440))
    if preview.mode != "RGB":
        preview = preview.convert("RGB")
    preview.save(buf, format="JPEG", quality=85)
    img_bytes = buf.getvalue()

    client = get_gemini_client()
    last_err = None
    for model_name in _ordered_vision_models():
        try:
            resp = await asyncio.to_thread(
                client.models.generate_content,
                model=model_name,
                contents=[
                    prompt,
                    types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                ],
                config=types.GenerateContentConfig(temperature=0.1, max_output_tokens=750),
            )
            raw = (resp.text or "").strip()
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL).strip()
            data = json.loads(raw)
            if isinstance(data, dict):
                if scale_info and len(scale_info) == 4 and isinstance(data.get("actions"), list):
                    ox, oy, sw, sh = [int(v) for v in scale_info]
                    for st in data["actions"]:
                        if not isinstance(st, dict):
                            continue
                        b2d = st.get("box_2d")
                        if isinstance(b2d, (list, tuple)) and len(b2d) == 4:
                            try:
                                ymin, xmin, ymax, xmax = [float(v) for v in b2d]
                                if 0 <= ymin < ymax <= 1000 and 0 <= xmin < xmax <= 1000 and sw > 0 and sh > 0:
                                    px = max(ox + 2, min(ox + sw - 2, int(ox + ((xmin + xmax) / 2000.0) * sw)))
                                    py = max(oy + 2, min(oy + sh - 2, int(oy + ((ymin + ymax) / 2000.0) * sh)))
                                    st["coords"] = [px, py]
                                    if (st.get("action") or "").strip().lower() == "click_text":
                                        st["action"] = "click_coords"
                            except Exception:
                                pass
                return data
        except Exception as e:
            _record_model_failure(model_name, e)
            last_err = e

    return {
        "status": "blocked",
        "narration": "Desktop planner couldn't reach vision model.",
        "summary": f"Planner failed: {last_err}",
        "actions": [],
    }


def _check_abort(is_cancelled_fn: Optional[Callable[[], bool]]) -> None:
    from skills.system_control.input_engine import did_human_take_over, reset_human_takeover
    if is_cancelled_fn and is_cancelled_fn():
        raise HumanTakeoverRequested("Stopped immediately on user request or Escape.")
    if did_human_take_over():
        reset_human_takeover()
        raise HumanTakeoverRequested("Yielded control because you moved the mouse or pressed Escape, Sir.")


def _broadcast_guidance_callout(action: str, x: int, y: int, label: str, x2: Optional[int] = None, y2: Optional[int] = None) -> None:
    from core.ui_bridge import broadcast_screen_draw
    if action == "drag_select" and x2 is not None and y2 is not None:
        lx = min(x, x2)
        ty = min(y, y2) - 10
        w = max(80, abs(x2 - x) + 12)
        h = max(26, abs(y2 - y) + 20)
        broadcast_screen_draw("highlight", x=lx, y=ty, w=w, h=h, label=label or "Select here", color="butter", anchor_mode="topleft", duration=10.0, coord_space="physical")
        broadcast_screen_draw("arrow", from_x=max(40, lx - 85), from_y=max(40, ty - 70), to_x=lx + 4, to_y=ty + 10, label="Drag across here", color="coral", duration=10.0, coord_space="physical")
    else:
        broadcast_screen_draw("circle", x=x, y=y, w=68, h=42, label=label or "Click here", color="butter", anchor_mode="center", duration=9.0, coord_space="physical")


async def run_desktop_goal(
    goal: str,
    mode: str = "action",
    target_app: str = "",
    is_cancelled_fn: Optional[Callable[[], bool]] = None,
    max_steps: int = _MAX_STEPS,
) -> Dict[str, Any]:
    """
    Autonomously executes or visually guides a multi-step Windows desktop goal.
    Returns structured dict: {success, status, steps_taken, message}.
    """
    from core.ui_bridge import broadcast_state, broadcast_screen_draw
    from core.guardrails.loop_guard import loop_guard
    from core.guardrails.safety_engine import safety_guard
    from core.vision.screen_engine import capture_screen_image, locate_ui_element_on_screen
    from core.decision_router import decision_router
    from skills.system_control.input_engine import (
        click_screen_point,
        drag_screen_points,
        hover_screen_point,
        type_text_direct,
        dispatch_system_hotkey,
        reset_human_takeover,
        did_human_take_over,
    )
    from skills.system_control.open_app import hybrid_launch as launch_application

    clean_mode = "guidance" if (mode or "").strip().lower() in ("guide", "guidance", "show", "teach") else "action"
    reset_human_takeover()
    executed_log: List[str] = []

    try:
        # Optional initial focus/open if caller named target_app explicitly and not visible in foreground
        if target_app and clean_mode == "action":
            init_state = await asyncio.to_thread(_get_live_context_snapshot)
            active_title = ((init_state.get("active") or {}).get("title") or "").lower()
            if target_app.strip().lower() not in active_title:
                broadcast_state("acting", tool=f"Opening {target_app}...")
                res_msg = await asyncio.to_thread(launch_application, target_app.strip())
                executed_log.append(f"open_app({target_app}): {res_msg}")
                await asyncio.sleep(0.75)

        for turn in range(max_steps):
            _check_abort(is_cancelled_fn)

            state = await asyncio.to_thread(_get_live_context_snapshot)
            img, scale_info = await asyncio.to_thread(capture_screen_image, False, 1440)
            plan = await _plan_next_desktop_steps(goal, clean_mode, state, executed_log, img, scale_info)

            status = (plan.get("status") or "in_progress").strip().lower()
            narration = (plan.get("narration") or "").strip()
            actions = plan.get("actions") or []

            if narration:
                broadcast_state("acting" if clean_mode == "action" else "guiding", tool=narration[:60])

            if status == "completed":
                base_msg = (plan.get("summary") or f"Completed: {goal}").strip()
                obs = (plan.get("observed_answer") or "").strip()
                ocr_readback = (state.get("ocr_text") or "").strip()[:350]
                parts = [base_msg]
                if obs and obs not in base_msg:
                    parts.append(f"Visible details: {obs}")
                elif ocr_readback:
                    parts.append(f"Screen text: {ocr_readback}")
                return {"success": True, "status": "completed", "steps_taken": executed_log, "message": " | ".join(parts)}

            if status in ("needs_user", "blocked") or not actions:
                msg = plan.get("summary") or narration or "Paused for your confirmation or manual input."
                return {"success": status == "needs_user", "status": status, "steps_taken": executed_log, "message": msg}

            win_title = ((state.get("active") or {}).get("title") or "")[:60]

            for step in actions[:3]:
                _check_abort(is_cancelled_fn)
                act = (step.get("action") or "").strip().lower()
                target = (step.get("target") or step.get("text") or "").strip()

                # LoopGuard check per atomic step
                lg = loop_guard.check_and_record("desktop_goal", act, target or str(step.get("coords") or ""), win_title)
                if not lg["allowed"]:
                    executed_log.append(f"LOOP_GUARDED({act}, {target})")
                    return {
                        "success": False,
                        "status": "loop_stopped",
                        "steps_taken": executed_log,
                        "message": lg["reason"],
                    }

                # Sensitivity guard on destructive / external send steps
                if act == "hotkey" and target.lower() in ("ctrl+delete", "shift+delete"):
                    safety = safety_guard.evaluate_action("folder_file", action="delete", target=win_title)
                    if safety.requires_confirmation:
                        return {
                            "success": False,
                            "status": "needs_confirmation",
                            "steps_taken": executed_log,
                            "message": safety.confirmation_prompt or "Confirmation required before deleting.",
                        }

                # GUIDANCE MODE: illuminate without taking clicks
                if clean_mode == "guidance":
                    if act == "drag_select":
                        from skills.system_control.ocr_engine import find_drag_span_bounds
                        span = await asyncio.to_thread(
                            find_drag_span_bounds,
                            step.get("start_text") or target,
                            step.get("end_text") or "",
                            True,
                            state.get("ocr_lines"),
                        )
                        if span and span.get("found"):
                            _broadcast_guidance_callout(act, span["start_x"], span["start_y"], f"Highlight: {target[:28]}", span["end_x"], span["end_y"])
                            executed_log.append(f"guided drag '{target}'")
                        elif step.get("from_coords") and step.get("to_coords"):
                            fc, tc = step["from_coords"], step["to_coords"]
                            _broadcast_guidance_callout(act, int(fc[0]), int(fc[1]), target[:28], int(tc[0]), int(tc[1]))
                            executed_log.append(f"guided drag coords {fc}->{tc}")
                    else:
                        hit = await asyncio.to_thread(_resolve_target_fast, target, state.get("ocr_lines"))
                        if not hit and target:
                            hit = await locate_ui_element_on_screen(target, active_window_only=True)
                        if hit and hit.get("found"):
                            _broadcast_guidance_callout(act, int(hit["x"]), int(hit["y"]), target[:32])
                            executed_log.append(f"guided click '{target}' at ({hit['x']},{hit['y']})")
                        elif step.get("coords"):
                            cx, cy = int(step["coords"][0]), int(step["coords"][1])
                            _broadcast_guidance_callout(act, cx, cy, target[:32])
                            executed_log.append(f"guided coords ({cx},{cy})")
                    return {
                        "success": True,
                        "status": "guided",
                        "steps_taken": executed_log,
                        "message": narration or f"Highlighted next step for '{goal}' on screen.",
                    }

                # ACTION MODE EXECUTION
                if act in ("open_app", "focus_window"):
                    if act == "focus_window":
                        from skills.system_control.window_manager import focus_window
                        msg = await asyncio.to_thread(focus_window, target)
                    else:
                        msg = await asyncio.to_thread(launch_application, target)
                    executed_log.append(f"{act}({target}) -> {msg[:70]}")
                    await asyncio.sleep(0.55)

                elif act in ("click_text", "double_click_text", "right_click_text", "hover_text"):
                    hit = await asyncio.to_thread(_resolve_target_fast, target, state.get("ocr_lines"))
                    if not hit and target:
                        hit = await locate_ui_element_on_screen(target, active_window_only=True)
                    if not hit or not hit.get("found"):
                        # Fallback to planner-provided coords (map from image pixel space to physical desktop)
                        if step.get("coords") and len(step["coords"]) == 2:
                            ox, oy, rw, rh = scale_info
                            raw_x, raw_y = float(step["coords"][0]), float(step["coords"][1])
                            cx = int(ox + raw_x * (rw / max(1, preview_w(img))))
                            cy = int(oy + raw_y * (rh / max(1, preview_h(img))))
                            hit = {"found": True, "x": cx, "y": cy}
                        else:
                            executed_log.append(f"{act}({target}) -> NOT FOUND")
                            break
                    px, py = int(hit["x"]), int(hit["y"])
                    broadcast_screen_draw(action="click" if "double" not in act else "double_click", x=px, y=py, w=42, h=42, label=target[:28], color="sky", duration=1.4, coord_space="physical")
                    if act == "hover_text":
                        res = await asyncio.to_thread(hover_screen_point, px, py, 0.35)
                    else:
                        res = await asyncio.to_thread(
                            click_screen_point,
                            px,
                            py,
                            act == "double_click_text",
                            act == "right_click_text",
                            True,
                        )
                    if did_human_take_over():
                        _check_abort(is_cancelled_fn)
                    executed_log.append(f"{act}({target}) @ ({px},{py})")
                    await asyncio.sleep(0.35)

                elif act == "click_coords" and step.get("coords"):
                    ox, oy, rw, rh = scale_info
                    raw_x, raw_y = float(step["coords"][0]), float(step["coords"][1])
                    if rw > preview_w(img) and raw_x <= preview_w(img) and raw_y <= preview_h(img):
                        cx = int(ox + raw_x * (rw / max(1, preview_w(img))))
                        cy = int(oy + raw_y * (rh / max(1, preview_h(img))))
                    else:
                        cx, cy = int(raw_x), int(raw_y)
                    broadcast_screen_draw(action="click", x=cx, y=cy, w=42, h=42, label=target[:24] or "Click", color="sky", duration=1.2, coord_space="physical")
                    await asyncio.to_thread(click_screen_point, cx, cy, False, False, True)
                    if did_human_take_over():
                        _check_abort(is_cancelled_fn)
                    executed_log.append(f"click_coords({cx},{cy})")
                    await asyncio.sleep(0.35)

                elif act == "drag_select":
                    from skills.system_control.ocr_engine import find_drag_span_bounds
                    s_txt = step.get("start_text") or target
                    e_txt = step.get("end_text") or ""
                    span = await asyncio.to_thread(find_drag_span_bounds, s_txt, e_txt, True, state.get("ocr_lines"))
                    if span and span.get("found"):
                        sx, sy, ex, ey = span["start_x"], span["start_y"], span["end_x"], span["end_y"]
                    elif step.get("from_coords") and step.get("to_coords"):
                        fc, tc = step["from_coords"], step["to_coords"]
                        ox, oy, rw, rh = scale_info
                        iw, ih = max(1, preview_w(img)), max(1, preview_h(img))
                        sx = int(ox + float(fc[0]) * (rw / iw)) if rw > iw and float(fc[0]) <= iw else int(fc[0])
                        sy = int(oy + float(fc[1]) * (rh / ih)) if rh > ih and float(fc[1]) <= ih else int(fc[1])
                        ex = int(ox + float(tc[0]) * (rw / iw)) if rw > iw and float(tc[0]) <= iw else int(tc[0])
                        ey = int(oy + float(tc[1]) * (rh / ih)) if rh > ih and float(tc[1]) <= ih else int(tc[1])
                    else:
                        from core.vision.screen_engine import locate_multiple_on_screen
                        batch = await locate_multiple_on_screen(
                            [f"start of text '{s_txt}'", f"end of text '{e_txt or s_txt}'"],
                            active_window_only=True,
                        )
                        h1, h2 = batch[0], batch[1]
                        if not (h1 and h1.get("found") and h2 and h2.get("found")):
                            executed_log.append(f"drag_select({s_txt}) -> NOT FOUND")
                            break
                        sx, sy, ex, ey = int(h1["x"]), int(h1["y"]), int(h2["x"]), int(h2["y"])
                    broadcast_screen_draw(
                        action="highlight",
                        x=min(sx, ex),
                        y=min(sy, ey) - 8,
                        w=max(40, abs(ex - sx) + 8),
                        h=max(22, abs(ey - sy) + 18),
                        label="Selecting",
                        color="sky",
                        anchor_mode="topleft",
                        duration=2.5,
                        coord_space="physical",
                    )
                    res = await asyncio.to_thread(drag_screen_points, sx, sy, ex, ey, False)
                    if did_human_take_over():
                        _check_abort(is_cancelled_fn)
                    executed_log.append(f"drag_select({sx},{sy}->{ex},{ey}): {res[:60]}")
                    await asyncio.sleep(0.3)

                elif act == "hotkey":
                    await asyncio.to_thread(dispatch_system_hotkey, target)
                    executed_log.append(f"hotkey({target})")
                    await asyncio.sleep(0.28)

                elif act == "type_text":
                    txt = step.get("text") or target
                    await asyncio.to_thread(type_text_direct, txt)
                    if step.get("press_enter"):
                        await asyncio.sleep(0.15)
                        await asyncio.to_thread(dispatch_system_hotkey, "enter")
                    executed_log.append(f"type_text('{txt[:25]}', enter={bool(step.get('press_enter'))})")
                    await asyncio.sleep(0.45)

                elif act == "scroll":
                    from skills.system_control.scroll import scroll
                    raw_scroll = getattr(scroll, "_func", None) or getattr(scroll, "func", None) or getattr(scroll, "__wrapped__", None) or scroll
                    direction = (step.get("direction") or "down").lower()
                    raw_amt = int(step.get("amount") or 4)
                    amt_px = raw_amt * 120 if raw_amt <= 25 else raw_amt
                    await asyncio.to_thread(raw_scroll, direction, amt_px)
                    executed_log.append(f"scroll({direction}, {amt_px}px)")
                    await asyncio.sleep(0.35)

                elif act == "wait":
                    await asyncio.sleep(min(2.5, max(0.15, float(step.get("seconds") or 0.5))))
                    executed_log.append("wait")

            # Fast post-batch verification via Decision 2 multimodal check (~700ms)
            if executed_log:
                await asyncio.sleep(0.3)
                after_state = await asyncio.to_thread(_get_live_context_snapshot)
                after_img, _ = await asyncio.to_thread(capture_screen_image, False, 1024)
                ver = await decision_router.evaluate_step(
                    goal=goal,
                    step_summary="; ".join(executed_log[-4:]),
                    screenshot_b64=_pil_to_b64_jpeg(after_img),
                    ocr_snippet=after_state.get("ocr_text", ""),
                )
                if ver.get("goal_complete"):
                    done_msg = (ver.get("reason") or narration or f"Done: completed '{goal}' in {len(executed_log)} step(s).").strip()
                    ocr_readback = (after_state.get("ocr_text") or "").strip()[:350]
                    if ocr_readback:
                        done_msg = f"{done_msg} | Visible screen text: {ocr_readback}"
                    return {
                        "success": True,
                        "status": "completed",
                        "steps_taken": executed_log,
                        "message": done_msg,
                    }

        return {
            "success": bool(executed_log),
            "status": "max_steps_reached",
            "steps_taken": executed_log,
            "message": f"Executed {len(executed_log)} step(s) for '{goal}'. Please check screen.",
        }
    except HumanTakeoverRequested as e:
        return {"success": False, "status": "human_takeover", "steps_taken": executed_log, "message": str(e)}
    except Exception as e:
        log.error(f"[DesktopOperator] Failed on goal '{goal}': {e}")
        return {"success": False, "status": "error", "steps_taken": executed_log, "message": f"Desktop operator error: {e}"}


def preview_w(img: Any) -> int:
    return int(getattr(img, "width", 1280) or 1280)


def preview_h(img: Any) -> int:
    return int(getattr(img, "height", 720) or 720)
