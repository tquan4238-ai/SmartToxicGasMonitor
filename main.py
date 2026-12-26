import math
import random
import sys
from collections import deque

import numpy as np
from PyQt5.QtCore import QDateTime, Qt, QTimer
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import QApplication, QMainWindow, QVBoxLayout

from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

from ui_smart_gas_monitor import Ui_MainWindow


class GasChartWidget(FigureCanvas):
    """Lightweight embedded Matplotlib chart showing live data + AI forecast."""

    def __init__(self, line_color="#2563EB", fill_color="#DBEAFE", pred_color="#F97316", parent=None):
        self.fig = Figure(figsize=(4.2, 1.55), dpi=100, facecolor="#FFFFFF")
        super().__init__(self.fig)
        self.setParent(parent)
        self.ax = self.fig.add_subplot(111)
        self.line_color = line_color
        self.fill_color = fill_color
        self.pred_color = pred_color
        self.fig.subplots_adjust(left=0.13, right=0.97, top=0.88, bottom=0.22)
        self.update_chart([], [])

    def update_chart(self, history, forecast):
        self.ax.clear()
        self.ax.set_facecolor("#FAFCFF")
        self.ax.grid(True, linestyle="--", linewidth=0.6, color="#E2E8F0", alpha=0.9)
        self.ax.spines["top"].set_visible(False)
        self.ax.spines["right"].set_visible(False)
        self.ax.spines["left"].set_color("#CBD5E1")
        self.ax.spines["bottom"].set_color("#CBD5E1")
        self.ax.tick_params(axis="both", labelsize=8, colors="#64748B")

        if not history:
            self.ax.text(
                0.5,
                0.5,
                "Đang chờ dữ liệu cảm biến...",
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

        x_hist = np.arange(len(history))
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

        if forecast:
            x_pred = np.arange(len(history) - 1, len(history) - 1 + len(forecast) + 1)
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

        all_vals = list(history) + list(forecast)
        y_min = max(0.0, min(all_vals) * 0.85)
        y_max = max(all_vals) * 1.15 + 2.0
        self.ax.set_ylim(y_min, y_max)
        self.ax.set_xlim(0, max(16, len(history) + len(forecast)))
        self.ax.set_xlabel("Mẫu thời gian", fontsize=7.5, color="#64748B", labelpad=2)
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

    # Safety thresholds (µg/m³)
    THRESHOLDS = {
        "CO": (450.0, 800.0),   # (warning, danger)
        "NO2": (60.0, 120.0),
        "SO2": (40.0, 90.0),
        "O3": (80.0, 140.0),
    }

    def __init__(self):
        super().__init__()
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)

        # Keep logo crisp with proper aspect ratio
        logo_pix = QPixmap(":/assets/assets/marvell_logo.png")
        if not logo_pix.isNull():
            self.ui.lblLogo.setScaledContents(False)
            self.ui.lblLogo.setPixmap(
                logo_pix.scaled(210, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )

        # Application state
        self.auto_mode = False
        self.sim_running = True
        self.tick_count = 0

        # Rolling history buffers for sensor data
        self.history = {
            "CO": deque(maxlen=15),
            "NO2": deque(maxlen=15),
            "SO2": deque(maxlen=15),
            "O3": deque(maxlen=15),
        }
        self.current_values = {
            "CO": 265.0,
            "NO2": 32.0,
            "SO2": 18.0,
            "O3": 48.0,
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
        self.ui.btnSimToggle.clicked.connect(self.toggle_simulation)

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

        # Sensor update timer (1.5s)
        self.sensor_timer = QTimer(self)
        self.sensor_timer.timeout.connect(self.update_sensor_data)
        self.sensor_timer.start(1500)

        # Seed a few initial points so charts look clean right away
        self.ui.btnSimToggle.setText("Tạm dừng mô phỏng")
        self.ui.lblApiStatus.setText("API: CONNECTED (DEMO)")
        self.ui.lblApiStatus.setStyleSheet("font-size: 12px; font-weight: 700; color: #059669;")
        for _ in range(8):
            self.update_sensor_data()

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

    def toggle_simulation(self):
        self.sim_running = not self.sim_running
        if self.sim_running:
            self.sensor_timer.start(1500)
            self.ui.btnSimToggle.setText("Tạm dừng mô phỏng")
            self.ui.lblApiStatus.setText("API: CONNECTED (DEMO)")
            self.ui.lblApiStatus.setStyleSheet("font-size: 12px; font-weight: 700; color: #059669;")
        else:
            self.sensor_timer.stop()
            self.ui.btnSimToggle.setText("Chạy dữ liệu mô phỏng")
            self.ui.lblApiStatus.setText("API: WAITING...")
            self.ui.lblApiStatus.setStyleSheet("font-size: 12px; font-weight: 600; color: #64748B;")

    def _predict_next(self, series, steps=4):
        """Simple linear-regression AI trend forecast for the next few samples."""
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

    def fetch_sensor_data(self):
        """
        Demo sensor generator (replace this method with your real ESP32/API request).
        Active fan speed & mist pump gently reduce simulated toxic gas concentrations.
        """
        self.tick_count += 1
        fan_effect = self.ui.sliderFan.value() * 3.5
        pump_effect = 6.0 if self.ui.btnPump.isChecked() else 0.0
        cooling = fan_effect + pump_effect

        wave = math.sin(self.tick_count * 0.35)
        self.current_values["CO"] = max(
            120.0, min(950.0, self.current_values["CO"] + wave * 18.0 + random.uniform(-10, 14) - cooling * 1.4)
        )
        self.current_values["NO2"] = max(
            10.0, min(160.0, self.current_values["NO2"] + wave * 3.5 + random.uniform(-2.5, 3.2) - cooling * 0.25)
        )
        self.current_values["SO2"] = max(
            5.0, min(120.0, self.current_values["SO2"] + wave * 2.0 + random.uniform(-1.5, 2.0) - cooling * 0.18)
        )
        self.current_values["O3"] = max(
            15.0, min(170.0, self.current_values["O3"] + math.cos(self.tick_count * 0.28) * 4.0 + random.uniform(-2.5, 3.0) - cooling * 0.22)
        )
        return dict(self.current_values)

    def update_sensor_data(self):
        data = self.fetch_sensor_data()
        for key, val in data.items():
            self.history[key].append(round(val, 1))

        self._update_gas_card("CO", data["CO"], self.ui.lblCOValue, self.ui.lblCOHint)
        self._update_gas_card("NO2", data["NO2"], self.ui.lblNO2Value, self.ui.lblNO2Hint)
        self._update_gas_card("SO2", data["SO2"], self.ui.lblSO2Value, self.ui.lblSO2Hint)
        self._update_gas_card("O3", data["O3"], self.ui.lblO3Value, self.ui.lblO3Hint)

        self._update_overall_status(data)

        if self.auto_mode:
            self._apply_auto_ventilation()

        self.chart_co.update_chart(list(self.history["CO"]), self._predict_next(self.history["CO"]))
        self.chart_no2.update_chart(list(self.history["NO2"]), self._predict_next(self.history["NO2"]))
        self.chart_o3.update_chart(list(self.history["O3"]), self._predict_next(self.history["O3"]))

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


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    window = SmartGasMonitorWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
