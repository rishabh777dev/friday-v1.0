import sys
import os
import json
import threading
import asyncio
from PyQt6.QtCore import Qt, QTimer, QRectF, QPointF, pyqtSignal, QObject
from PyQt6.QtGui import QPainter, QColor, QBrush, QPen, QFont, QRadialGradient, QLinearGradient
from PyQt6.QtWidgets import QApplication, QWidget

# Add project root to sys.path
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from core.orb_engine_official import render_official_frame

# Exact Colors per State
STATE_COLORS = {
    "idle": QColor(56, 189, 248),        # Sky Cyan
    "breathing": QColor(56, 189, 248),   # Sky Cyan
    "speaking": QColor(56, 189, 248),    # Sky Cyan
    "listening": QColor(34, 197, 94),    # Emerald Green
    "solving": QColor(168, 85, 247),     # Purple Violet
    "thinking": QColor(168, 85, 247),    # Purple Violet
    "working": QColor(234, 179, 8),      # Golden Yellow
    "searching": QColor(59, 130, 246),   # Electric Blue
    "connecting": QColor(56, 189, 248)   # Cyan
}

class WSBridge(QObject):
    state_changed = pyqtSignal(str, str, str) # state, text, tool
    audio_level_changed = pyqtSignal(float)

class DynamicIslandWindow(QWidget):
    def __init__(self):
        super().__init__()
        
        # 100% True Windows Per-Pixel Alpha Blending
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        
        # Geometry: centered directly beneath laptop webcam
        self.max_width = 340
        self.win_height = 44
        
        screen = QApplication.primaryScreen().geometry()
        pos_x = (screen.width() - self.max_width) // 2
        pos_y = 6
        self.setGeometry(pos_x, pos_y, self.max_width, self.win_height)
        
        # Morphing Geometry (Smooth Spring Interpolation)
        self.current_width = 44.0
        self.target_width = 44.0
        self.text_opacity = 0.0
        self.target_text_opacity = 0.0
        
        # Live State
        self.state = "breathing"
        self.status_text = ""
        self.tool_info = ""
        self.time = 0.0
        self.audio_level = 0.15
        
        # Official Thinking Orb rendered canvas size (28px)
        self.orb_size = 28.0
        
        # 60 FPS Render Loop
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_animation)
        self.timer.start(16)
        
        # Drag support
        self._dragging = False
        self._drag_pos = None

        # WebSocket Bridge for Live Friday State Sync
        self.bridge = WSBridge()
        self.bridge.state_changed.connect(self.on_state_change)
        self.bridge.audio_level_changed.connect(self.on_audio_level)
        self.start_ws_listener()

        self.show()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._dragging and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._dragging = False

    def on_state_change(self, state, text, tool):
        self.state = state.lower()
        self.tool_info = tool

        # In Idle & Listening -> Compact Circle (44px)
        # In Speaking, Searching, Working, Solving, Connecting -> Expanded Pill (240px)
        if self.state in ["idle", "breathing", "listening"]:
            self.target_width = 44.0
            self.target_text_opacity = 0.0
            self.status_text = ""
        else:
            self.target_width = 250.0
            self.target_text_opacity = 1.0
            if tool:
                self.status_text = tool.upper()
            elif self.state == "speaking":
                self.status_text = "SPEAKING"
            elif self.state in ["searching", "screen"]:
                self.status_text = "SEARCHING"
            elif self.state in ["working", "open_app"]:
                self.status_text = "WORKING"
            elif self.state in ["solving", "thinking"]:
                self.status_text = "SOLVING"
            elif self.state == "connecting":
                self.status_text = "CONNECTING"
            else:
                self.status_text = self.state.upper()

        self.update()

    def on_audio_level(self, level):
        self.audio_level = self.audio_level * 0.6 + level * 0.4

    def update_animation(self):
        self.time += 0.016 # True real-time seconds
        # Smooth spring interpolation for width & text opacity
        self.current_width += (self.target_width - self.current_width) * 0.18
        self.text_opacity += (self.target_text_opacity - self.text_opacity) * 0.20
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        
        # 1. 100% Transparent Canvas Background
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        
        # 2. Centered Morphing Capsule
        w = max(44.0, self.current_width)
        h = self.win_height - 2.0
        x = (self.max_width - w) / 2.0
        y = 1.0
        
        capsule_rect = QRectF(x, y, w, h)
        radius = h / 2.0
        
        # Deep Obsidian Glass Capsule
        bg_brush = QBrush(QColor(24, 28, 36, 248))
        painter.setBrush(bg_brush)
        painter.setPen(QPen(QColor(255, 255, 255, 24), 1.0))
        painter.drawRoundedRect(capsule_rect, radius, radius)
        
        active_color = STATE_COLORS.get(self.state, STATE_COLORS["connecting"])
        
        # 3. If Expanded: Draw Left Status Text & Right Dots
        if self.text_opacity > 0.05 and w > 100:
            # Left Text
            text_alpha = int(240 * self.text_opacity)
            painter.setPen(QColor(240, 244, 248, text_alpha))
            font = QFont("Segoe UI", 9, QFont.Weight.Bold)
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8)
            painter.setFont(font)
            
            text_rect = QRectF(x + 22, y, 105, h)
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.status_text)
            
            # Right Three Dots (•••)
            dots_start_x = x + w - 36
            for i in range(3):
                dot_x = dots_start_x + (i * 7)
                dot_y = y + h / 2.0
                pulse = 0.5 + 0.5 * math.sin(self.time * 3.5 + (i * 0.6))
                dot_alpha = int((80 + 175 * pulse) * self.text_opacity)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(active_color.red(), active_color.green(), active_color.blue(), dot_alpha)))
                painter.drawEllipse(QPointF(dot_x, dot_y), 1.8, 1.8)

        # 4. Center Thinking Orb Coordinates
        if w <= 60:
            orb_origin_x = x + (w - self.orb_size) / 2.0
        else:
            orb_origin_x = x + (w / 2.0) + 16.0 - (self.orb_size / 2.0)
        orb_origin_y = y + (h - self.orb_size) / 2.0
        
        # Soft ambient glow behind official orb
        glow_cx = orb_origin_x + (self.orb_size / 2.0)
        glow_cy = orb_origin_y + (self.orb_size / 2.0)
        glow_grad = QRadialGradient(QPointF(glow_cx, glow_cy), 18.0)
        glow_grad.setColorAt(0.0, QColor(active_color.red(), active_color.green(), active_color.blue(), 65))
        glow_grad.setColorAt(1.0, QColor(active_color.red(), active_color.green(), active_color.blue(), 0))
        painter.setBrush(QBrush(glow_grad))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(glow_cx, glow_cy), 18.0, 18.0)
        
        # 5. Render Exact Official Jakub Antalik Frame
        frame = render_official_frame(self.state, self.orb_size, self.time)
        
        # Paint Official Dots
        for d in frame.get("dots", []):
            dot_x = orb_origin_x + d["x"]
            dot_y = orb_origin_y + d["y"]
            dot_r = max(0.8, d["r"])
            
            # Map white balance & alpha from official engine
            dot_alpha = int(d.get("a", 1.0) * 255)
            painter.setBrush(QBrush(QColor(active_color.red(), active_color.green(), active_color.blue(), dot_alpha)))
            painter.drawEllipse(QPointF(dot_x, dot_y), dot_r, dot_r)

    def start_ws_listener(self):
        async def _ws_loop():
            import websockets
            while True:
                try:
                    async with websockets.connect("ws://127.0.0.1:8765") as ws:
                        async for msg in ws:
                            data = json.loads(msg)
                            if data.get("type") == "state":
                                self.bridge.state_changed.emit(
                                    data.get("state", "breathing"),
                                    data.get("text", ""),
                                    data.get("tool", "")
                                )
                            elif data.get("type") == "audio_level":
                                self.bridge.audio_level_changed.emit(float(data.get("level", 0.0)))
                except Exception:
                    await asyncio.sleep(2.0)

        def _thread_target():
            asyncio.run(_ws_loop())

        t = threading.Thread(target=_thread_target, daemon=True)
        t.start()

def launch_dynamic_island():
    app = QApplication.instance() or QApplication(sys.argv)
    window = DynamicIslandWindow()
    sys.exit(app.exec())

if __name__ == "__main__":
    launch_dynamic_island()
