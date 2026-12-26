import math
import random
import sys
from collections import deque

import numpy as np
import requests
from PyQt5.QtCore import QDateTime, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import QApplication, QMainWindow, QVBoxLayout

from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

from ui_smart_gas_monitor import Ui_MainWindow

# Open-Meteo Air Quality API (Ho Chi Minh City — Free, no API key required)
HCMC_LAT = 10.8231
HCMC_LON = 106.6297
OPEN_METEO_URL = (
    "https://air-quality-api.open-meteo.com/v1/air-quality"
    f"?latitude={HCMC_LAT}&longitude={HCMC_LON}"
    "&current=carbon_monoxide,nitrogen_dioxide,sulphur_dioxide,ozone"
    "&hourly=carbon_monoxide,nitrogen_dioxide,sulphur_dioxide,ozone"
    "&past_hours=12&forecast_hours=1&timezone=Asia%2FHo_Chi_Minh"
)


class AirQualityWorker(QThread):
    """Background worker thread to fetch real Open-Meteo data without freezing UI."""

    data_ready = pyqtSignal(dict)
    error_occurred = pyqtSignal(str)

    def run(self):
        try:
            resp = requests.get(OPEN_METEO_URL, timeout=10)
            resp.raise_for_status()
            payload = resp.json()

            cur = payload.get("current", {})
            hourly = payload.get("hourly", {})

            def clean_series(raw_list, fallback_val):
                cleaned = []
                for v in raw_list:
                    if v is not None:
                        cleaned.append(round(float(v), 1))
                return cleaned if cleaned else [round(float(fallback_val), 1)]

            co_now = float(cur.get("carbon_monoxide", 0.0))
            no2_now = float(cur.get("nitrogen_dioxide", 0.0))
            so2_now = float(cur.get("sulphur_dioxide", 0.0))
            o3_now = float(cur.get("ozone", 0.0))

            raw_times = hourly.get("time", [])
            time_labels = [t.split("T")[-1][:5] for t in raw_times] if raw_times else []
            cur_time = cur.get("time", "")
            updated_label = cur_time.split("T")[-1][:5] if "T" in cur_time else "--:--"

            result = {
                "current": {
                    "CO": round(co_now, 1),
                    "NO2": round(no2_now, 1),
                    "SO2": round(so2_now, 1),
                    "O3": round(o3_now, 1),
                },
                "history": {
                    "CO": clean_series(hourly.get("carbon_monoxide", []), co_now),
                    "NO2": clean_series(hourly.get("nitrogen_dioxide", []), no2_now),
                    "SO2": clean_series(hourly.get("sulphur_dioxide", []), so2_now),
                    "O3": clean_series(hourly.get("ozone", []), o3_now),
                },
                "time_labels": time_labels,
                "updated_at": updated_label,
            }
            self.data_ready.emit(result)
        except Exception as exc:
            self.error_occurred.emit(str(exc))


class GasChartWidget(FigureCanvas):
    """Lightweight embedded Matplotlib chart showing real/live data + AI forecast."""

    def __init__(self, line_color="#2563EB", fill_color="#DBEAFE", pred_color="#F97316", parent=None):
        self.fig = Figure(figsize=(4.2, 1.55), dpi=100, facecolor="#FFFFFF")
        super().__init__(self.fig)
        self.setParent(parent)
        self.ax = self.fig.add_subplot(111)
        self.line_color = line_color
        self.fill_color = fill_color
        self.pred_color = pred_color
        self.fig.subplots_adjust(left=0.14, right=0.97, top=0.88, bottom=0.23)
        self.update_chart([], [], [])

    def update_chart(self, history, forecast, time_labels=None, xlabel="Thời gian (TP.HCM)"):
        self.ax.clear()
        self.ax.set_facecolor("#FAFCFF")
        self.ax.grid(True, linestyle="--", linewidth=0.6, color="#E2E8F0", alpha=0.9)
        self.ax.spines["top"].set_visible(False)
        self.ax.spines["right"].set_visible(False)
        self.ax.spines["left"].set_color("#CBD5E1")
        self.ax.spines["bottom"].set_color("#CBD5E1")
        self.ax.tick_params(axis="both", labelsize=7.5, colors="#64748B")

        if not history:
            self.ax.text(
                0.5,
                0.5,
                "Đang tải dữ liệu thật từ Open-Meteo...",
                ha="center",
                va="center",
                fontsize=9,
                color="#94A3B8",
                transform=self.ax.transAxes,
            )
            self.ax.set_xticks([])
            self.ax.set_yticks([])
            self.draw_idle()
            return

        n_hist = len(history)
        x_hist = np.arange(n_hist)
        y_hist = np.array(history, dtype=float)

        self.ax.plot(
            x_hist,
            y_hist,
            color=self.line_color,
            linewidth=2.0,
            marker="o",
            markersize=3,
            label="Thực tế",
        )
        self.ax.fill_between(x_hist, y_hist, color=self.fill_color, alpha=0.45)

        n_pred = len(forecast) if forecast else 0
        if forecast:
            x_pred = np.arange(n_hist - 1, n_hist - 1 + n_pred + 1)
            y_pred = np.concatenate(([y_hist[-1]], np.array(forecast, dtype=float)))
            self.ax.plot(
                x_pred,
                y_pred,
                color=self.pred_color,
                linewidth=1.9,
                linestyle="--",
                marker="o",
                markersize=2.8,
                label="AI Dự đoán",
            )

        all_vals = list(history) + list(forecast or [])
        y_min = max(0.0, min(all_vals) * 0.85)
        y_max = max(all_vals) * 1.15 + 2.0
        self.ax.set_ylim(y_min, y_max)
        total_pts = n_hist + n_pred
        self.ax.set_xlim(0, max(12, total_pts - 1))

        # Show real clock labels on X-axis when in LIVE API mode
        if time_labels and len(time_labels) == n_hist:
            full_labels = list(time_labels) + [f"+{i}h" for i in range(1, n_pred + 1)]
            step = max(1, len(full_labels) // 6)
            tick_positions = list(range(0, len(full_labels), step))
            if (len(full_labels) - 1) not in tick_positions:
                tick_positions.append(len(full_labels) - 1)
            self.ax.set_xticks(tick_positions)
            self.ax.set_xticklabels([full_labels[i] for i in tick_positions], fontsize=7)

        self.ax.set_xlabel(xlabel, fontsize=7.5, color="#64748B", labelpad=2)
        self.ax.legend(
            loc="upper left",
            frameon=True,
            facecolor="#FFFFFF",
            edgecolor="#E2E8F0",
            fontsize=7.5,
            ncol=2,
        )
        self.draw_idle()


class SmartGasMonitorWindow(QMainWindow):
    """Main interactive controller for Smart Toxic Gas & Ventilation System."""

    # Realistic urban air-quality safety thresholds (µg/m³)
    THRESHOLDS = {
        "CO": (1500.0, 4000.0),  # (warning, danger)
        "NO2": (60.0, 120.0),
        "SO2": (40.0, 90.0),
        "O3": (100.0, 160.0),
    }

    def __init__(self):
        super().__init__()
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)

        # Keep Marvell logo crisp with proper aspect ratio
        logo_pix = QPixmap(":/assets/assets/marvell_logo.png")
        if not logo_pix.isNull():
            self.ui.lblLogo.setScaledContents(False)
            self.ui.lblLogo.setPixmap(
                logo_pix.scaled(210, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )

        # Application state: start directly in REAL LIVE API mode!
        self.auto_mode = False
        self.live_mode = True
        self.tick_count = 0
        self.worker = None
        self.time_labels = []

        # Rolling history buffers for sensor data
        self.history = {
            "CO": deque(maxlen=15),
            "NO2": deque(maxlen=15),
            "SO2": deque(maxlen=15),
            "O3": deque(maxlen=15),
        }
        self.current_values = {
            "CO": 0.0,
            "NO2": 0.0,
            "SO2": 0.0,
            "O3": 0.0,
        }

        # Embed 3 live Matplotlib charts into Qt Designer placeholder widgets
        self.chart_co = self._mount_chart(
            self.ui.chartContainerCO, line_color="#2563EB", fill_color="#BFDBFE", pred_color="#F97316"
        )
        self.chart_no2 = self._mount_chart(
            self.ui.chartContainerNO2, line_color="#7C3AED", fill_color="#DDD6FE", pred_color="#F97316"
        )
        self.chart_o3 = self._mount_chart(
            self.ui.chartContainerO3, line_color="#059669", fill_color="#A7F3D0", pred_color="#F97316"
        )

        # Wire UI signals
        self.ui.btnMode.clicked.connect(self.toggle_mode)
        self.ui.sliderFan.valueChanged.connect(self.on_fan_changed)
        self.ui.btnPump.toggled.connect(self.on_pump_toggled)
        self.ui.btnLamp.toggled.connect(self.on_lamp_toggled)
        self.ui.btnSimToggle.clicked.connect(self.toggle_data_source)

        # Initialize controls
        self.on_fan_changed(0)
        self.on_pump_toggled(False)
        self.on_lamp_toggled(False)
        self._update_mode_ui()

        # Real-time clock timer (1s)
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.update_clock)
        self.clock_timer.start(1000)
        self.update_clock()

        # Live Open-Meteo API refresh timer (every 60s)
        self.api_timer = QTimer(self)
        self.api_timer.timeout.connect(self.request_live_api)

        # Demo simulation timer (1.5s, only active when user switches to DEMO)
        self.demo_timer = QTimer(self)
        self.demo_timer.timeout.connect(self.update_demo_data)

        # Start immediately in LIVE API mode
        self._enter_live_mode()

    def _mount_chart(self, container, line_color, fill_color, pred_color):
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        chart = GasChartWidget(line_color=line_color, fill_color=fill_color, pred_color=pred_color)
        layout.addWidget(chart)
        return chart

    def update_clock(self):
        now = QDateTime.currentDateTime()
        self.ui.lblClock.setText(now.toString("HH:mm:ss"))
        self.ui.lblDate.setText(now.toString("dd/MM/yyyy"))

    def toggle_mode(self):
        self.auto_mode = not self.auto_mode
        self._update_mode_ui()
        if self.auto_mode:
            self._apply_auto_ventilation()

    def _update_mode_ui(self):
        if self.auto_mode:
            self.ui.btnMode.setText("MODE: AUTO (TỰ ĐỘNG)")
            self.ui.btnMode.setStyleSheet(
                "QPushButton { background-color: #0284C7; color: #FFFFFF; "
                "border: 1.5px solid #0369A1; border-radius: 10px; "
                "font-size: 13px; font-weight: 700; padding: 10px 12px; }"
                "QPushButton:hover { background-color: #0369A1; }"
            )
            self.ui.sliderFan.setEnabled(False)
            self.ui.btnPump.setEnabled(False)
            self.ui.btnLamp.setEnabled(False)
        else:
            self.ui.btnMode.setText("MODE: MANUAL (THỦ CÔNG)")
            self.ui.btnMode.setStyleSheet(
                "QPushButton { background-color: #EFF6FF; color: #1D4ED8; "
                "border: 1.5px solid #BFDBFE; border-radius: 10px; "
                "font-size: 13px; font-weight: 700; padding: 10px 12px; }"
                "QPushButton:hover { background-color: #DBEAFE; border-color: #93C5FD; }"
            )
            self.ui.sliderFan.setEnabled(True)
            self.ui.btnPump.setEnabled(True)
            self.ui.btnLamp.setEnabled(True)

    def on_fan_changed(self, value):
        labels = {
            0: ("Speed: 0 (OFF)", "#64748B", "#F1F5F9"),
            1: ("Speed: 1 (LOW)", "#0284C7", "#E0F2FE"),
            2: ("Speed: 2 (MED)", "#0369A1", "#BAE6FD"),
            3: ("Speed: 3 (HIGH)", "#B45309", "#FEF3C7"),
        }
        text, fg, bg = labels.get(value, labels[0])
        self.ui.lblFanSpeed.setText(text)
        self.ui.lblFanSpeed.setStyleSheet(
            f"font-size: 13px; font-weight: 700; color: {fg}; "
            f"background-color: {bg}; border-radius: 6px; padding: 3px 8px;"
        )
        icon_path = ":/assets/assets/fan_on.png" if value > 0 else ":/assets/assets/fan_off.png"
        self.ui.lblFanIcon.setPixmap(QPixmap(icon_path))

    def on_pump_toggled(self, checked):
        if checked:
            self.ui.btnPump.setText("ON")
            self.ui.btnPump.setStyleSheet(
                "QPushButton { background-color: #0284C7; color: #FFFFFF; "
                "border: 1.5px solid #0369A1; border-radius: 10px; "
                "font-size: 13px; font-weight: 800; min-width: 96px; min-height: 38px; }"
                "QPushButton:hover { background-color: #0369A1; }"
            )
            self.ui.lblPumpIcon.setPixmap(QPixmap(":/assets/assets/pump_on.png"))
        else:
            self.ui.btnPump.setText("OFF")
            self.ui.btnPump.setStyleSheet(
                "QPushButton { background-color: #F1F5F9; color: #475569; "
                "border: 1.5px solid #CBD5E1; border-radius: 10px; "
                "font-size: 13px; font-weight: 800; min-width: 96px; min-height: 38px; }"
                "QPushButton:hover { background-color: #E2E8F0; }"
            )
            self.ui.lblPumpIcon.setPixmap(QPixmap(":/assets/assets/pump_off.png"))

    def on_lamp_toggled(self, checked):
        if checked:
            self.ui.btnLamp.setText("ON")
            self.ui.btnLamp.setStyleSheet(
                "QPushButton { background-color: #F59E0B; color: #FFFFFF; "
                "border: 1.5px solid #D97706; border-radius: 10px; "
                "font-size: 13px; font-weight: 800; min-width: 96px; min-height: 38px; }"
                "QPushButton:hover { background-color: #D97706; }"
            )
            self.ui.lblLampIcon.setPixmap(QPixmap(":/assets/assets/lamp_on.png"))
        else:
            self.ui.btnLamp.setText("OFF")
            self.ui.btnLamp.setStyleSheet(
                "QPushButton { background-color: #F1F5F9; color: #475569; "
                "border: 1.5px solid #CBD5E1; border-radius: 10px; "
                "font-size: 13px; font-weight: 800; min-width: 96px; min-height: 38px; }"
                "QPushButton:hover { background-color: #E2E8F0; }"
            )
            self.ui.lblLampIcon.setPixmap(QPixmap(":/assets/assets/lamp_off.png"))

    # =========================================================================
    # DATA SOURCE SWITCHING: LIVE REAL API (OPEN-METEO) vs DEMO SIMULATION
    # =========================================================================
    def toggle_data_source(self):
        if self.live_mode:
            self._enter_demo_mode()
        else:
            self._enter_live_mode()

    def _enter_live_mode(self):
        self.live_mode = True
        self.demo_timer.stop()
        self.ui.btnSimToggle.setText("Chuyển sang Mô phỏng (DEMO)")
        self.ui.lblApiStatus.setText("API: ĐANG TẢI OPEN-METEO...")
        self.ui.lblApiStatus.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #0284C7;")
        self.api_timer.start(60000)  # Refresh real API every 60 seconds
        self.request_live_api()

    def _enter_demo_mode(self):
        self.live_mode = False
        self.api_timer.stop()
        self.time_labels = []
        for k in self.history:
            self.history[k].clear()
        self.current_values = {"CO": 620.0, "NO2": 36.0, "SO2": 22.0, "O3": 54.0}
        self.ui.btnSimToggle.setText("Quay lại API Thật (TP.HCM)")
        self.ui.lblApiStatus.setText("MODE: MÔ PHỎNG (DEMO)")
        self.ui.lblApiStatus.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #D97706;")
        for _ in range(8):
            self.update_demo_data()
        self.demo_timer.start(1500)

    def request_live_api(self):
        if not self.live_mode:
            return
        if self.worker is not None and self.worker.isRunning():
            return
        self.worker = AirQualityWorker(self)
        self.worker.data_ready.connect(self._on_live_data_ready)
        self.worker.error_occurred.connect(self._on_live_api_error)
        self.worker.start()

    def _on_live_data_ready(self, payload):
        if not self.live_mode:
            return
        cur = payload["current"]
        hist = payload["history"]
        self.current_values = dict(cur)
        self.time_labels = payload.get("time_labels", [])

        for key in ("CO", "NO2", "SO2", "O3"):
            self.history[key].clear()
            for v in hist[key]:
                self.history[key].append(v)

        updated_at = payload.get("updated_at", "--:--")
        self.ui.lblApiStatus.setText(f"API: OPEN-METEO LIVE ({updated_at})")
        self.ui.lblApiStatus.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #059669;")
        self._render_all(xlabel="Giờ thực tế TP.HCM & Dự báo (+h)")

    def _on_live_api_error(self, _err_msg):
        if not self.live_mode:
            return
        self.ui.lblApiStatus.setText("API: MẤT KẾT NỐI (THỬ LẠI...)")
        self.ui.lblApiStatus.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #DC2626;")

    def _predict_next(self, series, steps=4):
        """Linear-regression AI trend forecast for the next steps."""
        if len(series) < 3:
            return []
        y = np.array(series, dtype=float)
        x = np.arange(len(y))
        window = min(6, len(y))
        slope, intercept = np.polyfit(x[-window:], y[-window:], 1)
        preds = []
        for s in range(1, steps + 1):
            val = max(0.0, slope * (len(y) - 1 + s) + intercept)
            preds.append(round(float(val), 1))
        return preds

    def update_demo_data(self):
        """Optional offline simulation mode (for testing fan/pump response quickly)."""
        self.tick_count += 1
        fan_effect = self.ui.sliderFan.value() * 8.0
        pump_effect = 14.0 if self.ui.btnPump.isChecked() else 0.0
        cooling = fan_effect + pump_effect

        wave = math.sin(self.tick_count * 0.35)
        self.current_values["CO"] = max(
            180.0, min(4200.0, self.current_values["CO"] + wave * 65.0 + random.uniform(-35, 55) - cooling * 3.0)
        )
        self.current_values["NO2"] = max(
            10.0, min(150.0, self.current_values["NO2"] + wave * 4.0 + random.uniform(-2.5, 3.5) - cooling * 0.15)
        )
        self.current_values["SO2"] = max(
            5.0, min(110.0, self.current_values["SO2"] + wave * 2.5 + random.uniform(-1.5, 2.5) - cooling * 0.12)
        )
        self.current_values["O3"] = max(
            15.0, min(180.0, self.current_values["O3"] + math.cos(self.tick_count * 0.28) * 5.0 + random.uniform(-3.0, 3.5) - cooling * 0.14)
        )

        for key, val in self.current_values.items():
            self.history[key].append(round(val, 1))
        self._render_all(xlabel="Mẫu thời gian (Mô phỏng DEMO)")

    def _render_all(self, xlabel):
        data = self.current_values
        self._update_gas_card("CO", data["CO"], self.ui.lblCOValue, self.ui.lblCOHint)
        self._update_gas_card("NO2", data["NO2"], self.ui.lblNO2Value, self.ui.lblNO2Hint)
        self._update_gas_card("SO2", data["SO2"], self.ui.lblSO2Value, self.ui.lblSO2Hint)
        self._update_gas_card("O3", data["O3"], self.ui.lblO3Value, self.ui.lblO3Hint)

        self._update_overall_status(data)

        if self.auto_mode:
            self._apply_auto_ventilation()

        labels = self.time_labels if self.live_mode else None
        self.chart_co.update_chart(list(self.history["CO"]), self._predict_next(self.history["CO"]), labels, xlabel)
        self.chart_no2.update_chart(list(self.history["NO2"]), self._predict_next(self.history["NO2"]), labels, xlabel)
        self.chart_o3.update_chart(list(self.history["O3"]), self._predict_next(self.history["O3"]), labels, xlabel)

    def _gas_level(self, gas, value):
        warn, danger = self.THRESHOLDS[gas]
        if value >= danger:
            return "danger"
        if value >= warn:
            return "warning"
        return "safe"

    def _update_gas_card(self, gas, value, lbl_val, lbl_hint):
        lbl_val.setText(f"{value:.1f} µg/m³")
        level = self._gas_level(gas, value)
        if level == "danger":
            lbl_hint.setText("Mức độ: Nguy hiểm")
            lbl_hint.setStyleSheet("font-size: 11px; font-weight: 700; color: #DC2626;")
        elif level == "warning":
            lbl_hint.setText("Mức độ: Cảnh báo")
            lbl_hint.setStyleSheet("font-size: 11px; font-weight: 700; color: #D97706;")
        else:
            lbl_hint.setText("Mức độ: An toàn")
            lbl_hint.setStyleSheet("font-size: 11px; font-weight: 600; color: #10B981;")

    def _update_overall_status(self, data):
        levels = [self._gas_level(k, v) for k, v in data.items()]
        if "danger" in levels:
            self.ui.lblStatusBadge.setText("DANGER")
            self.ui.lblStatusBadge.setStyleSheet(
                "background-color: #EF4444; color: #FFFFFF; font-size: 18px; "
                "font-weight: 800; border-radius: 10px; padding: 12px; letter-spacing: 0.8px;"
            )
        elif "warning" in levels:
            self.ui.lblStatusBadge.setText("WARNING")
            self.ui.lblStatusBadge.setStyleSheet(
                "background-color: #F59E0B; color: #FFFFFF; font-size: 18px; "
                "font-weight: 800; border-radius: 10px; padding: 12px; letter-spacing: 0.8px;"
            )
        else:
            self.ui.lblStatusBadge.setText("SAFE")
            self.ui.lblStatusBadge.setStyleSheet(
                "background-color: #10B981; color: #FFFFFF; font-size: 18px; "
                "font-weight: 800; border-radius: 10px; padding: 12px; letter-spacing: 0.8px;"
            )

    def _apply_auto_ventilation(self):
        levels = [self._gas_level(k, v) for k, v in self.current_values.items()]
        if "danger" in levels:
            self.ui.sliderFan.setValue(3)
            self.ui.btnPump.setChecked(True)
            self.ui.btnLamp.setChecked(True)
        elif "warning" in levels:
            self.ui.sliderFan.setValue(2)
            self.ui.btnPump.setChecked(True)
            self.ui.btnLamp.setChecked(False)
        else:
            self.ui.sliderFan.setValue(0)
            self.ui.btnPump.setChecked(False)
            self.ui.btnLamp.setChecked(False)

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            self.worker.wait(1500)
        super().closeEvent(event)


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    window = SmartGasMonitorWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
