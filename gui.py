import sys
import os

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import math
import random
import numpy as np
import asyncio
import websockets
import threading
from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QLabel, QGraphicsDropShadowEffect
from PyQt6.QtCore import QTimer, Qt, QPointF, pyqtSignal, QObject
from PyQt6.QtGui import QColor, QBrush, QPainter

# --- CONFIGURATION ---
WINDOW_SIZE = 450
PARTICLE_COUNT = 2500
SPHERE_RADIUS = 70
ROTATION_SPEED = 0.005
# Colors (R, G, B, Alpha)
BG_COLOR = QColor(10, 12, 16, 255)       # Deep Matte Dark
CORE_COLOR = QColor(0, 255, 255, 200)    # Cyan Core
OUTER_COLOR = QColor(0, 120, 255, 100)   # Blue Outer

class UiUpdater(QObject):
    """A QObject to safely update the UI from another thread."""
    new_amplitude = pyqtSignal(float)

class WebSocketClient(threading.Thread):
    """A thread that runs a WebSocket client to receive audio levels."""
    def __init__(self, updater: UiUpdater):
        super().__init__()
        self.updater = updater
        self.daemon = True  # Allows main thread to exit even if this thread is running

    async def connect_and_listen(self):
        """Connects to the WebSocket server and listens for messages."""
        # Try a range of ports in case the server selected a different one
        ports = range(8765, 8775)
        while True:
            connected = False
            for port in ports:
                uri = f"ws://localhost:{port}"
                try:
                    async with websockets.connect(uri) as websocket:
                        print(f"🔊 Connected to WebSocket server on port {port}")
                        connected = True
                        async for message in websocket:
                            try:
                                amplitude = float(message)
                                self.updater.new_amplitude.emit(amplitude)
                            except ValueError:
                                pass  # Ignore non-float messages
                except (websockets.exceptions.ConnectionClosedError, OSError):
                    # Try the next port
                    continue

            if not connected:
                print("🔌 WebSocket connection lost. Retrying in 3 seconds...")
                await asyncio.sleep(3)

    def run(self):
        """Runs the asyncio event loop."""
        asyncio.run(self.connect_and_listen())


class ParticleSphere(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FRIDAY INTERFACE")
        self.setFixedSize(WINDOW_SIZE, WINDOW_SIZE)
        
        # Make window frameless and transparent capable
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # Initialize Particles (Spherical Fibonacci Lattice)
        self.particles = []
        self.base_points = []
        
        golden_ratio = (1 + 5**0.5) / 2
        for i in range(PARTICLE_COUNT):
            theta = 2 * math.pi * i / golden_ratio
            phi = math.acos(1 - 2 * (i + 0.5) / PARTICLE_COUNT)
            
            x = math.cos(theta) * math.sin(phi)
            y = math.sin(theta) * math.sin(phi)
            z = math.cos(phi)
            
            self.base_points.append(np.array([x, y, z]))
            
        self.base_points = np.array(self.base_points)
        
        # Animation State
        self.angle_y = 0.0
        self.angle_x = 0.0
        self.amplitude = 0.0 # Audio level (0.0 to 1.0)
        
        # UI Updater
        self.updater = UiUpdater()
        self.updater.new_amplitude.connect(self.set_amplitude)
        
        # WebSocket Client
        self.ws_client = WebSocketClient(self.updater)
        self.ws_client.start()

        # Timer for 60 FPS
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_animation)
        self.timer.start(16) # ~60 FPS

    def set_amplitude(self, val):
        """ Call this from your backend with volume level (0.0 to 1.0) """
        # Smooth scaling to prevent jerky movement
        self.amplitude = self.amplitude * 0.8 + val * 0.2

    def update_animation(self):
        # Auto-rotate
        self.angle_y += ROTATION_SPEED
        self.angle_x += ROTATION_SPEED * 0.1
        
        # Amplitude decay
        self.amplitude = max(self.amplitude - 0.01, 0.0)
        
        # Trigger repaint
        self.update()

    def draw_audio_bars(self, painter, rect):
        """ Draws a digital audio wave/amplifier visualization """
        bar_count = 18
        bar_width = 2
        spacing = 5
        max_height = 10
        center_x = rect.width() / 2
        base_y = rect.height() - 70  # Position above "LISTENING..." text

        # Color setup
        painter.setPen(Qt.PenStyle.NoPen)
        color = QColor(CORE_COLOR)
        
        # Draw bars
        total_width = (bar_count * bar_width) + ((bar_count - 1) * spacing)
        start_x = center_x - (total_width / 2)

        for i in range(bar_count):
            x = start_x + i * (bar_width + spacing)
            
            # Distance from center (0 to 1)
            dist = abs(i - bar_count / 2) / (bar_count / 2)
            
            # Wave shape math:
            # 1. Taper edges (center is higher) -> (1 - dist)
            # 2. Moving sine wave -> math.sin(self.angle_y * speed + i)
            
            # Base shape
            shape_factor = (1.0 - dist) ** 0.5
            
            # Motion
            wave_factor = math.sin(self.angle_y * 20 + i * 0.5) * 0.5 + 0.5
            
            # Audio reaction (amplitude drives height)
            # Min height 3px (so it's visible as dots when silent)
            height = 3 + (self.amplitude * max_height * shape_factor * wave_factor)
            
            # Add some high-tech jitter if speaking
            if self.amplitude > 0.1:
                height += random.uniform(0, 5)

            # Opacity based on height (taller = brighter)
            alpha = int(100 + (height / max_height) * 155)
            color.setAlpha(min(255, alpha))
            painter.setBrush(color)

            # Draw rounded bar
            painter.drawRoundedRect(
                int(x), 
                int(base_y - height / 2), 
                int(bar_width), 
                int(height), 
                2, 2
            )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # 1. Draw Background (Rounded)
        painter.setBrush(QBrush(BG_COLOR))
        painter.setPen(Qt.PenStyle.NoPen)
        rect = self.rect()
        center = rect.center()
        painter.drawRoundedRect(rect, 40, 40)

        # 2. Calculate Rotation Matrices
        cy = math.cos(self.angle_y)
        sy = math.sin(self.angle_y)
        cx = math.cos(self.angle_x)
        sx = math.sin(self.angle_x)

        # Matrix math for efficiency
        # Rotate Y
        rotated = self.base_points.copy()
        temp_x = rotated[:, 0] * cy - rotated[:, 2] * sy
        temp_z = rotated[:, 0] * sy + rotated[:, 2] * cy
        rotated[:, 0] = temp_x
        rotated[:, 2] = temp_z
        
        # Rotate X
        temp_y = rotated[:, 1] * cx - rotated[:, 2] * sx
        rotated[:, 2] = rotated[:, 1] * sx + rotated[:, 2] * cx
        rotated[:, 1] = temp_y

        # 3. Apply Audio Reactivity (Vibration)
        # We push points outward based on amplitude and some noise
        # Creating a "ripple" effect
        
        current_radius = SPHERE_RADIUS + (self.amplitude * 40)
        
        # Draw Particles
        width_center = self.width() / 2
        height_center = self.height() / 2
        
        painter.setPen(Qt.PenStyle.NoPen)
        
        for i, point in enumerate(rotated):
            x, y, z = point
            
            # 3D Project to 2D
            # Perspective divide
            factor = 400 / (400 - z * 1.5) # Depth factor
            
            # Vibration Logic:
            # Outer particles vibrate more than inner ones
            vibrate = 1.0
            if self.amplitude > 0.05:
                # Simple "noise" using sin wave based on position
                noise = math.sin(i * 0.5 + self.angle_y * 10) 
                vibrate = 1.0 + (noise * self.amplitude * 0.2)

            px = width_center + x * current_radius * factor * vibrate
            py = height_center + y * current_radius * factor * vibrate
            
            # Size attenuation (things further away look smaller)
            size = 1.5 * factor
            
            # Color/Alpha attenuation (things further away look dimmer)
            alpha = int(255 * (factor - 0.4))
            alpha = max(0, min(255, alpha))
            
            # Differentiate "Core" particles from "Cloud"
            if i % 5 == 0:
                color = QColor(CORE_COLOR)
                color.setAlpha(alpha)
                painter.setBrush(color)
                painter.drawEllipse(QPointF(px, py), size * 1.2, size * 1.2)
            else:
                color = QColor(OUTER_COLOR)
                color.setAlpha(int(alpha * 0.6))
                painter.setBrush(color)
                painter.drawEllipse(QPointF(px, py), size, size)

        # 4. Draw Audio Amplifier Wave
        self.draw_audio_bars(painter, rect)

        # 5. Draw UI Overlays (Text)
        painter.setPen(QColor(255, 255, 255, 150))
        font = painter.font()
        font.setPointSize(14)
        font.setFamily("Segoe UI")
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter, "LISTENING...")

    # Enable Window Dragging
    def mousePressEvent(self, event):
        self.oldPos = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event):
        delta = QPointF(event.globalPosition().toPoint() - self.oldPos)
        self.move(self.x() + int(delta.x()), self.y() + int(delta.y()))
        self.oldPos = event.globalPosition().toPoint()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        # Test Key 'SPACE' to simulate speaking
        if event.key() == Qt.Key.Key_Space:
            self.amplitude = 1.0

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = ParticleSphere()
    window.show()
    sys.exit(app.exec())