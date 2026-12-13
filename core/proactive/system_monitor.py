import os
import asyncio
import logging
import psutil
from typing import Callable, Optional, Dict, Any, List

logger = logging.getLogger(__name__)

class SystemMonitor:
    """
    A background system health monitor using psutil.
    """
    def __init__(self) -> None:
        self._is_monitoring: bool = False
        self._monitor_task: Optional[asyncio.Task] = None
        self._alert_callback: Optional[Callable[[Dict[str, Any]], None]] = None
        self._cpu_history: List[float] = []

    def get_system_snapshot(self) -> Dict[str, Any]:
        """Return a dictionary containing the current system vitals."""
        cpu_usage = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory()
        
        # Disk usage (Windows OS drive fallback to '/')
        try:
            os_drive = os.environ.get("SystemDrive", "C:") + os.sep if os.name == "nt" else "/"
            disk = psutil.disk_usage(os_drive)
            disk_percent = disk.percent
        except Exception:
            disk_percent = 0.0

        # Battery status
        battery_percent = 100.0
        is_charging = True
        if hasattr(psutil, "sensors_battery"):
            battery = psutil.sensors_battery()
            if battery:
                battery_percent = battery.percent
                is_charging = battery.power_plugged

        # Top 5 processes by memory
        procs = []
        for proc in psutil.process_iter(['pid', 'name', 'memory_info']):
            try:
                if proc.info['memory_info']:
                    procs.append({
                        'pid': proc.info['pid'],
                        'name': proc.info['name'],
                        'memory_mb': proc.info['memory_info'].rss / (1024 * 1024)
                    })
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pass
        
        top_procs = sorted(procs, key=lambda p: p['memory_mb'], reverse=True)[:5]

        return {
            "cpu_percent": cpu_usage,
            "ram_percent": mem.percent,
            "disk_percent": disk_percent,
            "battery_percent": battery_percent,
            "is_charging": is_charging,
            "top_processes": top_procs
        }

    async def start_monitoring(self, alert_callback: Callable[[Dict[str, Any]], None]) -> None:
        """Start the async background loop polling every 5 seconds."""
        if self._is_monitoring:
            logger.warning("System monitor is already running.")
            return

        self._alert_callback = alert_callback
        self._is_monitoring = True
        self._cpu_history.clear()
        
        logger.info("SystemMonitor started.")
        self._monitor_task = asyncio.create_task(self._poll_loop())

    def stop_monitoring(self) -> None:
        """Stop the background monitoring loop."""
        self._is_monitoring = False
        if self._monitor_task and not self._monitor_task.done():
            self._monitor_task.cancel()
        logger.info("SystemMonitor stopped.")

    async def _poll_loop(self) -> None:
        # Initialize CPU percent blocking
        psutil.cpu_percent(interval=None)
        
        while self._is_monitoring:
            try:
                snapshot = await asyncio.to_thread(self.get_system_snapshot)
                self._analyze_anomalies(snapshot)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in SystemMonitor poll loop: {e}", exc_info=True)
                
            await asyncio.sleep(5.0)

    def _generate_alert(self, severity: str, message: str, details: Dict[str, Any], key: str = "") -> None:
        """Helper to invoke the alert callback."""
        alert = {
            "key": key or message,
            "severity": severity,
            "message": message,
            "details": details
        }
        logger.debug(f"SystemMonitor alert: {alert}")
        if self._alert_callback:
            try:
                self._alert_callback(alert)
            except Exception as e:
                logger.error(f"Error in alert callback: {e}", exc_info=True)

    def _analyze_anomalies(self, snapshot: Dict[str, Any]) -> None:
        """Check the snapshot for anomalies and trigger alerts."""
        cpu = snapshot["cpu_percent"]
        self._cpu_history.append(cpu)
        if len(self._cpu_history) > 3:
            self._cpu_history.pop(0)

        # CPU > 90% sustained for 3+ polls (15 seconds)
        if len(self._cpu_history) == 3 and all(c > 90.0 for c in self._cpu_history):
            self._generate_alert(
                "warning", 
                f"System CPU utilization is sustained at {int(cpu)} percent.", 
                {"cpu_percent": cpu, "history": list(self._cpu_history)},
                key="cpu_sustained_high"
            )

        # RAM > 85%
        if snapshot["ram_percent"] > 92.0:
            ram = int(snapshot["ram_percent"])
            self._generate_alert(
                "warning",
                f"System memory usage is elevated at {ram} percent.",
                {"ram_percent": snapshot["ram_percent"], "top_processes": snapshot["top_processes"]},
                key="ram_high"
            )

        # Battery < 20% and not charging
        if snapshot["battery_percent"] < 20.0 and not snapshot["is_charging"]:
            bat = int(snapshot["battery_percent"])
            self._generate_alert(
                "critical",
                f"Battery level is critical at {bat} percent and not connected to power.",
                {"battery_percent": snapshot["battery_percent"]},
                key="battery_critical"
            )

        # Process using > 4GB RAM
        for proc in snapshot["top_processes"]:
            if proc["memory_mb"] > 4096.0:
                mb = int(proc["memory_mb"])
                self._generate_alert(
                    "info",
                    f"Process {proc['name']} is using {mb} megabytes of RAM.",
                    {"process": proc},
                    key=f"proc_ram_{proc['name']}"
                )
