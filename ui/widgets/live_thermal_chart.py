"""Widget de gráfico em tempo real (Temp °C, Potência W e Ventoinhas RPM) com exportação CSV."""

import csv
import datetime
from typing import Tuple
from core.qt_compat import (
    QWidget, QPainter, QColor, QPen, QBrush, QLinearGradient, QPainterPath, QPointF, Qt, QFont
)
from ui.theme_tokens import ThemeTokens
from core.i18n import tr


class LiveThermalChart(QWidget):
    """Gráfico leve em QPainter com os últimos ~2 minutos de CPU/GPU °C, Watts e RPM."""

    MAX_SAMPLES = 80

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cpu_samples: list[float] = []
        self.gpu_samples: list[float] = []
        self.power_samples: list[float] = []
        self.rpm_samples: list[int] = []
        self.timestamps: list[str] = []
        self.peak_cpu: float = 0.0
        self.peak_gpu: float = 0.0
        self.peak_power: float = 0.0
        self.peak_rpm: int = 0
        self.metric_mode: str = "temp"
        self.setMinimumHeight(130)

    def set_metric_mode(self, mode: str) -> None:
        self.metric_mode = mode if mode in ("temp", "power", "fan") else "temp"
        self.update()

    def add_sample(
        self,
        cpu_temp: float,
        gpu_temp: float = 0.0,
        power_w: float = 0.0,
        fan_rpm: int = 0,
    ) -> None:
        c_val = max(0.0, float(cpu_temp))
        g_val = max(0.0, float(gpu_temp))
        p_val = max(0.0, float(power_w))
        r_val = max(0, int(fan_rpm))
        self.cpu_samples.append(c_val)
        self.gpu_samples.append(g_val)
        self.power_samples.append(p_val)
        self.rpm_samples.append(r_val)
        self.timestamps.append(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        if len(self.cpu_samples) > self.MAX_SAMPLES:
            self.cpu_samples = self.cpu_samples[-self.MAX_SAMPLES:]
            self.gpu_samples = self.gpu_samples[-self.MAX_SAMPLES:]
            self.power_samples = self.power_samples[-self.MAX_SAMPLES:]
            self.rpm_samples = self.rpm_samples[-self.MAX_SAMPLES:]
            self.timestamps = self.timestamps[-self.MAX_SAMPLES:]
        if c_val > self.peak_cpu:
            self.peak_cpu = c_val
        if g_val > self.peak_gpu:
            self.peak_gpu = g_val
        if p_val > self.peak_power:
            self.peak_power = p_val
        if r_val > self.peak_rpm:
            self.peak_rpm = r_val
        self.update()

    def reset_peaks(self) -> None:
        self.peak_cpu = self.cpu_samples[-1] if self.cpu_samples else 0.0
        self.peak_gpu = self.gpu_samples[-1] if self.gpu_samples else 0.0
        self.peak_power = self.power_samples[-1] if self.power_samples else 0.0
        self.peak_rpm = self.rpm_samples[-1] if self.rpm_samples else 0
        self.update()

    def export_csv(self, dst_path: str) -> Tuple[bool, str]:
        """Exporta o buffer atual do gráfico em CSV para análise externa."""
        if not dst_path:
            return False, "Caminho de destino inválido."
        if not self.cpu_samples:
            return False, "Ainda não há amostras coletadas para exportar."
        try:
            with open(dst_path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(["timestamp", "cpu_temp_c", "gpu_temp_c", "power_w", "fan_rpm"])
                for idx, cpu_t in enumerate(self.cpu_samples):
                    ts = self.timestamps[idx] if idx < len(self.timestamps) else ""
                    gpu_t = self.gpu_samples[idx] if idx < len(self.gpu_samples) else 0.0
                    pw = self.power_samples[idx] if idx < len(self.power_samples) else 0.0
                    rpm = self.rpm_samples[idx] if idx < len(self.rpm_samples) else 0
                    writer.writerow([ts, round(cpu_t, 1), round(gpu_t, 1), round(pw, 1), int(rpm)])
            return True, tr(f"{len(self.cpu_samples)} amostras exportadas para {dst_path}.")
        except OSError as e:
            return False, tr(f"Erro ao salvar CSV: {e}")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        w = float(self.width())
        h = float(self.height())
        painter.setPen(QPen(QColor("#262930"), 1))
        painter.setBrush(QColor(ThemeTokens.BG_APP))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 8, 8)

        pad_l, pad_r, pad_t, pad_b = 44.0, 14.0, 20.0, 14.0
        pw = max(30.0, w - pad_l - pad_r)
        ph = max(30.0, h - pad_t - pad_b)

        if self.metric_mode == "power":
            max_p = max([40.0] + self.power_samples)
            step = 50.0 if max_p > 120.0 else 25.0
            y_min, y_max = 0.0, max(step * 2, ((int(max_p // step) + 1) * step))
            ticks = [(y_max * frac, f"{y_max * frac:.0f}W", False) for frac in (0.25, 0.5, 0.75, 1.0)]
            series = (([float(v) for v in self.power_samples], ThemeTokens.COLOR_WARNING, 2.0, 48),)
            legends = ((ThemeTokens.COLOR_WARNING, "— Watts (CPU+GPU)"),)
        elif self.metric_mode == "fan":
            max_r = max([3000.0] + [float(r) for r in self.rpm_samples])
            y_min, y_max = 0.0, max(4000.0, ((int(max_r // 1000) + 1) * 1000.0))
            ticks = [(y_max * frac, f"{y_max * frac / 1000:.1f}k", False) for frac in (0.25, 0.5, 0.75, 1.0)]
            series = (([float(v) for v in self.rpm_samples], ThemeTokens.STATUS_GREEN, 2.0, 44),)
            legends = ((ThemeTokens.STATUS_GREEN, tr("— Ventoinha RPM")),)
        else:
            y_min, y_max = 30.0, 105.0
            ticks = [(float(d), f"{d}°", d == 90) for d in (40, 60, 80, 90)]
            series = (
                (self.gpu_samples, ThemeTokens.ACCENT_MUTED, 1.7, 25),
                (self.cpu_samples, ThemeTokens.ACCENT_STEEL, 2.0, 48),
            )
            legends = ((ThemeTokens.ACCENT_STEEL, "— CPU"), (ThemeTokens.ACCENT_MUTED, "— GPU"))

        def ty(v: float) -> float:
            norm = max(0.0, min(1.0, (v - y_min) / max(1.0, y_max - y_min)))
            return pad_t + ph * (1.0 - norm)

        painter.setFont(QFont(ThemeTokens.FONT_NAME, 8))
        for val_tick, lbl_tick, is_warn in ticks:
            yy = ty(val_tick)
            painter.setPen(
                QPen(
                    QColor("#5b2121" if is_warn else "#22252b"),
                    1,
                    Qt.PenStyle.DashLine if is_warn else Qt.PenStyle.DotLine,
                )
            )
            painter.drawLine(int(pad_l), int(yy), int(pad_l + pw), int(yy))
            painter.setPen(QColor("#f87171" if is_warn else ThemeTokens.TEXT_WHITE_40))
            painter.drawText(
                2,
                int(yy - 7),
                int(pad_l - 6),
                14,
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                lbl_tick,
            )

        n = len(self.cpu_samples)
        if n >= 2:
            for samples, col, width_px, fill_alpha in series:
                if self.metric_mode == "temp" and not any(s > 0.0 for s in samples):
                    continue
                path = QPainterPath()
                area = QPainterPath()
                for idx, val in enumerate(samples):
                    xx = pad_l + (idx / float(max(1, n - 1))) * pw
                    plot_val = val if (self.metric_mode != "temp" or val > 0.0) else y_min
                    yy = ty(plot_val)
                    pt = QPointF(xx, yy)
                    if idx == 0:
                        path.moveTo(pt)
                        area.moveTo(xx, pad_t + ph)
                        area.lineTo(pt)
                    else:
                        path.lineTo(pt)
                        area.lineTo(pt)
                area.lineTo(pad_l + pw, pad_t + ph)
                area.closeSubpath()

                grad = QLinearGradient(0, pad_t, 0, pad_t + ph)
                c_top = QColor(col)
                c_top.setAlpha(fill_alpha)
                c_bot = QColor(col)
                c_bot.setAlpha(0)
                grad.setColorAt(0.0, c_top)
                grad.setColorAt(1.0, c_bot)
                painter.fillPath(area, QBrush(grad))

                painter.setPen(QPen(QColor(col), width_px))
                painter.drawPath(path)

        painter.setFont(QFont(ThemeTokens.FONT_NAME, 8, QFont.Weight.DemiBold))
        if len(legends) == 2:
            painter.setPen(QColor(legends[0][0]))
            painter.drawText(int(w - 118), 14, legends[0][1])
            painter.setPen(QColor(legends[1][0]))
            painter.drawText(int(w - 64), 14, legends[1][1])
        else:
            painter.setPen(QColor(legends[0][0]))
            painter.drawText(int(w - 134), 14, legends[0][1])
        painter.end()
