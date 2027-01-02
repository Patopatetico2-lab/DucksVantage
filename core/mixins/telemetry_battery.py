"""Mixin de Telemetria em Tempo Real, Saúde da Bateria, Rede, Controles EDGE, Permissões UDEV e Autostart."""

import datetime
import glob
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import psutil
from typing import Any, Dict, List, Optional, Tuple
from core.models import (
    BatteryHistoryEntry, BatteryInfo, CPUMetrics, FanMetrics,
    GPUMetrics, NetworkPowerStatus, RAMMetrics, StorageDevice,
)
from core.permissions import PermissionsManager

try:
    import pynvml
    HAS_PYNVML = True
except ImportError:
    pynvml = None
    HAS_PYNVML = False

logger = logging.getLogger("ducksvantage.telemetry")


class TelemetryBatteryNetworkMixin:
    """Sensores de CPU/GPU/RAM/SSD/Fan/Bateria, Saúde da Bateria, EDGE, Rede, UDEV e Autostart."""

    # =========================================================================
    # ELITE 3: Battery Health Historian (Histórico Gráfico de Saúde em Wh)
    # =========================================================================
    def record_battery_snapshot(self) -> List[BatteryHistoryEntry]:
        """
        Registra o snapshot diário real de capacidade máxima (energy_full_wh vs energy_design_wh)
        e mantém uma linha do tempo histórica em ~/.config/ducksvantage/settings.json.
        """
        bat = self.get_battery_info()
        if not bat.available or bat.energy_design_wh <= 0:
            return []

        prev_raw = self.settings.get("battery_history", [])
        if not isinstance(prev_raw, list):
            prev_raw = []

        # Descartar quaisquer entradas sintéticas/estimadas legadas; manter somente leituras reais
        raw_hist = [
            dict(item) for item in prev_raw
            if isinstance(item, dict) and not item.get("estimated", False)
        ]

        today_str = datetime.date.today().isoformat()

        # Atualizar ou adicionar o ponto de hoje com os dados reais do sysfs
        today_entry = {
            "timestamp": today_str,
            "energy_full_wh": bat.energy_full_wh,
            "energy_design_wh": bat.energy_design_wh,
            "health_percent": bat.health_percent,
            "cycle_count": bat.cycle_count,
            "estimated": False,
        }
        if raw_hist and raw_hist[-1].get("timestamp") == today_str:
            raw_hist[-1] = today_entry
        else:
            raw_hist.append(today_entry)

        # Manter até 24 pontos históricos reais e só gravar no disco se houve alteração real
        raw_hist = raw_hist[-24:]
        if raw_hist != prev_raw:
            self.settings.set("battery_history", raw_hist)

        return [
            BatteryHistoryEntry(
                timestamp=str(item.get("timestamp", "")),
                energy_full_wh=float(item.get("energy_full_wh", bat.energy_full_wh)),
                energy_design_wh=float(item.get("energy_design_wh", bat.energy_design_wh)),
                health_percent=float(item.get("health_percent", bat.health_percent)),
                cycle_count=int(item.get("cycle_count", bat.cycle_count)),
                is_estimated=False,
            )
            for item in raw_hist
        ]

    def get_battery_history(self) -> List[BatteryHistoryEntry]:
        return self.record_battery_snapshot()


    # =========================================================================
    # Bateria: Exclusão Mútua (Conservation Mode vs. Rapid Charge) + ThinkPad Thresholds
    # =========================================================================
    def get_charge_stop_threshold(self) -> int:
        if self.paths.charge_end_threshold and os.path.exists(self.paths.charge_end_threshold):
            val = self._read_file_int(self.paths.charge_end_threshold, default=80)
            if 50 <= val <= 100:
                return val
        return max(60, min(95, int(self.settings.get("charge_stop_threshold", 80) or 80)))

    def set_charge_stop_threshold(self, pct: int, allow_elevation: bool = True) -> Tuple[bool, str]:
        target = max(60, min(100, int(pct)))
        self.settings.set("charge_stop_threshold", min(95, target))
        targets = []
        bat_dirs = getattr(self.paths, "extra_battery_dirs", None) or ([self.paths.battery_dir] if self.paths.battery_dir else [])
        for bdir in bat_dirs:
            end_p = os.path.join(bdir, "charge_control_end_threshold") if bdir else None
            if end_p and os.path.exists(end_p):
                targets.append((end_p, str(target)))
        if not targets and self.paths.charge_end_threshold and os.path.exists(self.paths.charge_end_threshold):
            targets.append((self.paths.charge_end_threshold, str(target)))
        if not targets:
            return False, "Controle de limite de carga (%) não encontrado neste hardware."
        ok, msg = PermissionsManager.write_multiple_sysfs_values(targets, allow_elevation=allow_elevation)
        if ok:
            self._last_conservation = (target <= 85)
            return True, f"Limite de carga configurado em {target}%."
        return False, msg

    def get_conservation_mode(self) -> bool:
        if self.paths.conservation_mode and os.path.exists(self.paths.conservation_mode):
            return self._read_file_int(self.paths.conservation_mode, default=0) == 1
        if self.paths.charge_end_threshold and os.path.exists(self.paths.charge_end_threshold):
            val = self._read_file_int(self.paths.charge_end_threshold, default=100)
            return 1 <= val <= 85
        return False

    def set_conservation_mode(self, enable: bool, allow_elevation: bool = True) -> Tuple[bool, str]:
        """
        Ativa/desativa o Modo de Conservação (~80%) ou charge_control_end_threshold (ThinkPad).
        Regra de Exclusão Mútua: se ativar Conservação, desativa Rapid Charge.
        """
        if not self.paths.conservation_mode and not self.paths.charge_end_threshold:
            return False, "Modo de Conservação não suportado neste modelo."

        if enable and self.get_rapid_charge():
            rc_ok, rc_msg = self.set_rapid_charge(False, allow_elevation=allow_elevation)
            if not rc_ok:
                return False, f"Falha ao desativar Carregamento Rápido antes da Conservação: {rc_msg}"

        if self.paths.conservation_mode and os.path.exists(self.paths.conservation_mode):
            val = "1" if enable else "0"
            ok, msg = PermissionsManager.write_sysfs_value(
                self.paths.conservation_mode, val, allow_elevation=allow_elevation
            )
        else:
            stop_pct = min(95, max(60, int(self.settings.get("charge_stop_threshold", 80) or 80))) if enable else 100
            ok, msg = self.set_charge_stop_threshold(stop_pct, allow_elevation=allow_elevation)

        if ok:
            self._last_conservation = enable
            if enable and bool(self.settings.get("one_time_full_charge_active", False)):
                self.settings.set("one_time_full_charge_active", False)
                self.settings.set("one_time_full_charge_until_ts", 0.0)
        return ok, msg

    def get_rapid_charge(self) -> bool:
        """Verifica se o Carregamento Rápido está ativo via rapid_charge sysfs ou charge_types."""
        if self.paths.rapid_charge and os.path.exists(self.paths.rapid_charge):
            return self._read_file_int(self.paths.rapid_charge, default=0) == 1
        if self.paths.charge_types:
            ct = self._read_file_text(self.paths.charge_types) or ""
            if "[Fast]" in ct:
                return True
            if "[Long_Life]" in ct or "[Standard]" in ct:
                return False
        if not self.features.rapid_charge:
            return False
        return bool(self.settings.get("rapid_charge", False))

    def set_rapid_charge(self, enable: bool, allow_elevation: bool = True) -> Tuple[bool, str]:
        """
        Ativa/desativa o Carregamento Rápido (Rapid Charge).
        Regra de Exclusão Mútua: se ativar Rapid Charge, desativa Modo de Conservação.
        """
        if not self.features.rapid_charge and not self.paths.rapid_charge and not self.paths.charge_types:
            return False, "Carregamento Rápido não suportado por este modelo."

        if enable and self.get_conservation_mode():
            if self.paths.conservation_mode and os.path.exists(self.paths.conservation_mode):
                c_ok, c_msg = PermissionsManager.write_sysfs_value(
                    self.paths.conservation_mode, "0", allow_elevation=allow_elevation
                )
                if not c_ok:
                    return False, f"Falha ao desativar Modo de Conservação antes do Carregamento Rápido: {c_msg}"
                self._last_conservation = False
            elif self.paths.charge_end_threshold and os.path.exists(self.paths.charge_end_threshold):
                c_ok, c_msg = self.set_charge_stop_threshold(100, allow_elevation=allow_elevation)
                if not c_ok:
                    return False, f"Falha ao remover limite de carga antes do Carregamento Rápido: {c_msg}"
                self._last_conservation = False

        if self.paths.rapid_charge and os.path.exists(self.paths.rapid_charge):
            ok, msg = PermissionsManager.write_sysfs_value(
                self.paths.rapid_charge, "1" if enable else "0", allow_elevation=allow_elevation
            )
            if ok:
                self.settings.set("rapid_charge", enable)
            return ok, msg

        if self.paths.charge_types and os.path.exists(self.paths.charge_types):
            ok, msg = PermissionsManager.write_sysfs_value(
                self.paths.charge_types,
                "Fast" if enable else "Standard",
                allow_elevation=allow_elevation,
            )
            if ok:
                self.settings.set("rapid_charge", enable)
                return True, f"Carregamento Rápido {'ativado' if enable else 'desativado'}."
            return False, msg

        return False, "Interface de Carregamento Rápido não encontrada no kernel."

    # =========================================================================
    # Controles do Painel EDGE (Fn-Lock, Câmera, USB Charging, Kbd Backlight, Touchpad)
    # =========================================================================
    def get_fn_lock(self) -> bool:
        if not self.paths.fn_lock:
            return False
        return self._read_file_int(self.paths.fn_lock, default=0) == 1

    def set_fn_lock(self, enable: bool) -> Tuple[bool, str]:
        if not self.paths.fn_lock:
            return False, "Controle de Fn-Lock não suportado neste modelo."
        ok, msg = PermissionsManager.write_sysfs_value(self.paths.fn_lock, "1" if enable else "0")
        if ok:
            self._last_fn_lock = enable
        return ok, msg

    def get_usb_charging(self) -> bool:
        if not self.paths.usb_charging:
            return False
        return self._read_file_int(self.paths.usb_charging, default=0) == 1

    def set_usb_charging(self, enable: bool, allow_elevation: bool = True) -> Tuple[bool, str]:
        if not self.paths.usb_charging:
            return False, "Always-On USB Charging não suportado neste modelo."
        return PermissionsManager.write_sysfs_value(
            self.paths.usb_charging, "1" if enable else "0", allow_elevation=allow_elevation
        )

    def get_camera_power(self) -> bool:
        """Retorna True se a webcam está ligada no chip EC (camera_power=1) ou False se bloqueada (0)."""
        if not self.paths.camera_power:
            return True
        return self._read_file_int(self.paths.camera_power, default=1) == 1

    def set_camera_power(self, enable: bool, allow_elevation: bool = True) -> Tuple[bool, str]:
        """Ativa (1) ou corta fisicamente (0) a alimentação da câmera via chip EC Lenovo."""
        if not self.paths.camera_power:
            return False, "Privacidade física da câmera via EC não suportada neste modelo."
        ok, msg = PermissionsManager.write_sysfs_value(
            self.paths.camera_power, "1" if enable else "0", allow_elevation=allow_elevation
        )
        if ok:
            return True, ("Câmera liberada no hardware." if enable else "Câmera bloqueada fisicamente no EC.")
        return False, msg

    def get_kbd_backlight(self) -> int:
        """Retorna o nível atual de brilho do teclado (0=Desligado, 1=Baixo, 2=Alto)."""
        if not self.paths.kbd_backlight:
            return 0
        return self._read_file_int(self.paths.kbd_backlight, default=0)

    def set_kbd_backlight(self, level: int) -> Tuple[bool, str]:
        """Define o brilho do teclado em /sys/class/leds/*kbd_backlight*/brightness."""
        if not self.paths.kbd_backlight:
            return False, "Controle de brilho do teclado via sysfs não disponível (controlado via hardware EC Fn+Espaço)."
        clamped = max(0, min(self.features.kbd_max_brightness, int(level)))
        ok, msg = PermissionsManager.write_sysfs_value(self.paths.kbd_backlight, str(clamped))
        if ok:
            self._last_kbd_bright = clamped
        return ok, msg

    @staticmethod
    def _get_desktop_session_info() -> Tuple[str, bool]:
        desktop = (
            os.environ.get("XDG_CURRENT_DESKTOP")
            or os.environ.get("XDG_SESSION_DESKTOP")
            or os.environ.get("DESKTOP_SESSION")
            or ""
        ).lower()
        is_wayland = bool(
            os.environ.get("WAYLAND_DISPLAY")
            or "wayland" in (os.environ.get("XDG_SESSION_TYPE") or "").lower()
        )
        return desktop, is_wayland

    def get_touchpad_status(self) -> bool:
        """Retorna True se o Touchpad estiver bloqueado (desativado)."""
        if self.paths.touchpad and os.path.exists(self.paths.touchpad):
            # ideapad_acpi/touchpad: 1 = ativo, 0 = bloqueado
            return self._read_file_int(self.paths.touchpad, default=1) == 0

        now = time.time()
        if self._cached_touchpad_status is not None and (now - self._last_touchpad_scan < 3.0):
            return self._cached_touchpad_status

        plat = os.environ.get("QT_QPA_PLATFORM", "").lower()
        has_display = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))
        desktop, _is_wayland = self._get_desktop_session_info()

        if plat not in ("offscreen", "minimal") and has_display:
            if "gnome" in desktop and shutil.which("gsettings"):
                try:
                    res = subprocess.run(
                        [
                            "gsettings", "get",
                            "org.gnome.desktop.peripherals.touchpad",
                            "send-events",
                        ],
                        capture_output=True, text=True, timeout=1.5
                    )
                    if res.returncode == 0:
                        val_low = res.stdout.strip().strip("'\"").lower()
                        if val_low in ("disabled", "enabled", "disabled-on-external-mouse"):
                            locked = (val_low == "disabled")
                            self._cached_touchpad_status = locked
                            self._last_touchpad_scan = now
                            return locked
                except Exception as e:
                    logger.debug("Falha no pkexec Wi-Fi power_save: %s", e)

            if (
                self._touchpad_event_name
                and ("kde" in desktop or "plasma" in desktop or not desktop)
                and (shutil.which("qdbus6") or shutil.which("qdbus"))
            ):
                qdbus_bin = "qdbus6" if shutil.which("qdbus6") else "qdbus"
                try:
                    res = subprocess.run(
                        [
                            qdbus_bin,
                            "org.kde.KWin",
                            f"/org/kde/KWin/InputDevice/{self._touchpad_event_name}",
                            "org.freedesktop.DBus.Properties.Get",
                            "org.kde.KWin.InputDevice",
                            "enabled",
                        ],
                        capture_output=True, text=True, timeout=1.5
                    )
                    if res.returncode == 0:
                        val_low = res.stdout.strip().lower()
                        if val_low in ("true", "false"):
                            locked = (val_low == "false")
                            self._cached_touchpad_status = locked
                            self._last_touchpad_scan = now
                            return locked
                except Exception as e:
                    logger.debug("Falha no pkexec Wi-Fi power_save: %s", e)

        return bool(self.settings.get("touchpad_locked", False))

    def set_touchpad_status(self, locked: bool, allow_elevation: bool = True) -> Tuple[bool, str]:
        if not self.features.touchpad_control:
            return False, "Controle de bloqueio do Touchpad não suportado neste dispositivo."

        applied = False
        if self.paths.touchpad and os.path.exists(self.paths.touchpad):
            ok, msg = PermissionsManager.write_sysfs_value(
                self.paths.touchpad, "0" if locked else "1", allow_elevation=allow_elevation
            )
            if ok:
                self.settings.set("touchpad_locked", locked)
                self._cached_touchpad_status = locked
                self._last_touchpad_scan = time.time()
                return True, f"Bloqueio do Touchpad {'ativado' if locked else 'desativado'}."
            return False, msg

        desktop, is_wayland = self._get_desktop_session_info()

        if "gnome" in desktop and shutil.which("gsettings"):
            try:
                res = subprocess.run(
                    [
                        "gsettings", "set",
                        "org.gnome.desktop.peripherals.touchpad",
                        "send-events",
                        "disabled" if locked else "enabled",
                    ],
                    capture_output=True, text=True, timeout=2
                )
                if res.returncode == 0:
                    applied = True
            except Exception:
                pass

        if (
            not applied
            and ("kde" in desktop or "plasma" in desktop or not desktop)
            and (shutil.which("qdbus6") or shutil.which("qdbus"))
            and self._touchpad_event_name
        ):
            qdbus_bin = "qdbus6" if shutil.which("qdbus6") else "qdbus"
            try:
                res = subprocess.run(
                    [
                        qdbus_bin,
                        "org.kde.KWin",
                        f"/org/kde/KWin/InputDevice/{self._touchpad_event_name}",
                        "org.freedesktop.DBus.Properties.Set",
                        "org.kde.KWin.InputDevice",
                        "enabled",
                        "false" if locked else "true",
                    ],
                    capture_output=True, text=True, timeout=2
                )
                if res.returncode == 0:
                    applied = True
            except Exception:
                pass

        if (
            not applied
            and not is_wayland
            and shutil.which("xinput")
            and self._touchpad_device_name
            and os.environ.get("DISPLAY")
        ):
            try:
                res = subprocess.run(
                    ["xinput", "disable" if locked else "enable", self._touchpad_device_name],
                    capture_output=True, text=True, timeout=2
                )
                if res.returncode == 0:
                    applied = True
            except Exception:
                pass

        if not applied:
            return False, "Não foi possível alterar o estado do Touchpad no compositor atual."

        self.settings.set("touchpad_locked", locked)
        self._cached_touchpad_status = locked
        self._last_touchpad_scan = time.time()
        return True, f"Bloqueio do Touchpad {'ativado' if locked else 'desativado'}."

    def get_auto_power_transition(self) -> bool:
        return bool(self.settings.get("auto_power_transition", True))

    def set_auto_power_transition(self, enable: bool) -> None:
        self.settings.set("auto_power_transition", enable)

    # =========================================================================
    # Telemetria Universal em Tempo Real (CPU, GPU, RAM, SSDs, Fans, Bateria)
    # =========================================================================
    def get_cpu_metrics(self) -> CPUMetrics:
        now = time.time()
        last_ts = float(getattr(self, "_last_cpu_usage_ts", 0.0) or 0.0)
        if last_ts > 0.0 and (now - last_ts) < 0.8 and hasattr(self, "_last_cpu_usage_val"):
            usage = float(self._last_cpu_usage_val)
        else:
            usage = psutil.cpu_percent(interval=None)
            self._last_cpu_usage_val = float(usage)
            self._last_cpu_usage_ts = now
        freq = psutil.cpu_freq()
        freq_mhz = freq.current if freq else 0.0
        cores = psutil.cpu_count(logical=True) or 1

        temp_c = 0.0
        if self.paths.cpu_temp_input:
            raw_temp = self._read_file_int(self.paths.cpu_temp_input, default=0)
            temp_c = raw_temp / 1000.0

        model_name = getattr(self, "_cached_cpu_model_name", "") or ""
        if not model_name:
            sys_cpu = getattr(getattr(self, "system_info", None), "cpu_model", "") or ""
            if sys_cpu and sys_cpu != "Processador":
                model_name = sys_cpu
            else:
                cpuinfo = self._read_file_text("/proc/cpuinfo")
                if cpuinfo:
                    for line in cpuinfo.splitlines():
                        if "model name" in line:
                            model_name = line.split(":", 1)[1].strip()
                            break
            self._cached_cpu_model_name = model_name or "Processador"
            model_name = self._cached_cpu_model_name
        vendor = self.get_cpu_vendor()

        pl1_w, pl2_w = self.get_cpu_tdp_limits()

        return CPUMetrics(
            usage_percent=usage,
            temperature_c=round(temp_c, 1),
            frequency_mhz=round(freq_mhz, 0),
            cores_count=cores,
            model_name=model_name,
            vendor=vendor,
            turbo_supported=self.features.turbo_boost,
            turbo_enabled=self.get_cpu_turbo(),
            governor=self.get_cpu_governor(),
            available_governors=self.get_available_cpu_governors(),
            pl_supported=self.features.custom_tdp,
            pl1_w=pl1_w,
            pl2_w=pl2_w,
            pl_max_w=95
        )

    def get_gpu_metrics(self) -> GPUMetrics:
        """
        Coleta telemetria da GPU suportando:
        1. NVIDIA via estado D3cold (sem acordar a GPU se suspensa), pynvml ou nvidia-smi.
        2. Fallback para AMD Radeon (amdgpu) ou Intel (i915/xe) via /sys/class/drm/card* e hwmon.
        """
        metrics = GPUMetrics()

        # Verificar estado de energia D3cold da GPU NVIDIA antes de invocar comandos (fail-closed)
        if self._is_nvidia_suspended():
            self._cached_gpu_throttle_reasons = []
            metrics.available = False
            metrics.vendor = "NVIDIA"
            metrics.name = self._cached_gpu_name or "NVIDIA GeForce (Optimus)"
            metrics.short_name = self._cached_gpu_short if self._cached_gpu_short != "GPU" else "GPU NVIDIA"
            metrics.runtime_state = "D3cold"
            return metrics

        # 1. Tentativa via pynvml (NVIDIA)
        if self._nvml_initialized and time.time() >= getattr(self, "_nvml_cooldown_until", 0.0):
            try:
                handle = pynvml.nvmlDeviceGetHandleByIndex(0)
                raw_name = pynvml.nvmlDeviceGetName(handle)
                name = raw_name.decode("utf-8") if isinstance(raw_name, bytes) else str(raw_name)
                temp = float(pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU))
                util = pynvml.nvmlDeviceGetUtilizationRates(handle)
                mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
                try:
                    power_w = pynvml.nvmlDeviceGetPowerUsage(handle) / 1000.0
                except Exception:
                    power_w = 0.0
                try:
                    clock_mhz = int(pynvml.nvmlDeviceGetClockInfo(handle, pynvml.NVML_CLOCK_GRAPHICS))
                except Exception:
                    clock_mhz = 0
                try:
                    pstate_str = f"P{int(pynvml.nvmlDeviceGetPerformanceState(handle))}"
                except Exception:
                    pstate_str = "P0"

                thr_reasons: List[str] = []
                try:
                    mask = int(pynvml.nvmlDeviceGetCurrentClocksThrottleReasons(handle))
                    flag_map = (
                        ("nvmlClocksEventReasonHwThermalSlowdown", "thermal_hw"),
                        ("nvmlClocksThrottleReasonHwThermalSlowdown", "thermal_hw"),
                        ("nvmlClocksEventReasonSwThermalSlowdown", "thermal_sw"),
                        ("nvmlClocksThrottleReasonSwThermalSlowdown", "thermal_sw"),
                        ("nvmlClocksEventReasonHwPowerBrakeSlowdown", "power_brake"),
                        ("nvmlClocksThrottleReasonHwPowerBrakeSlowdown", "power_brake"),
                        ("nvmlClocksEventReasonSwPowerCap", "power_cap"),
                        ("nvmlClocksThrottleReasonSwPowerCap", "power_cap"),
                    )
                    for attr_name, tag in flag_map:
                        bit_v = getattr(pynvml, attr_name, 0)
                        if bit_v and (mask & int(bit_v)) and tag not in thr_reasons:
                            thr_reasons.append(tag)
                except Exception as e:
                    logger.debug("Falha no pkexec Wi-Fi power_save: %s", e)
                self._cached_gpu_throttle_reasons = thr_reasons

                self._cached_gpu_name = name
                self._cached_gpu_short = self._format_short_gpu_name(name)
                return GPUMetrics(
                    available=True,
                    vendor="NVIDIA",
                    name=name,
                    short_name=self._cached_gpu_short,
                    runtime_state="Ativa",
                    temperature_c=temp,
                    utilization_percent=int(util.gpu),
                    clock_mhz=clock_mhz,
                    memory_used_mb=int(mem.used // (1024 * 1024)),
                    memory_total_mb=int(mem.total // (1024 * 1024)),
                    power_draw_w=round(power_w, 1),
                    pstate=pstate_str,
                    throttle_reasons=thr_reasons,
                )
            except Exception:
                # Cooldown curto antes de tentar fallback nvidia-smi para evitar acordar/travar GPU em loop
                self._nvml_cooldown_until = time.time() + 5.0
                return metrics

        # 2. Tentativa via nvidia-smi
        if self.nvidia_available and shutil.which("nvidia-smi") and not self._is_nvidia_suspended():
            now = time.time()
            if now - self._last_nvidia_smi_time < 2.5:
                if self._cached_nvidia_metrics is not None:
                    return self._cached_nvidia_metrics
            else:
                self._last_nvidia_smi_time = now
                try:
                    cmd = [
                        "nvidia-smi",
                        "--query-gpu=gpu_name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,clocks.current.graphics,pstate,clocks_event_reasons.hw_thermal_slowdown,clocks_event_reasons.sw_thermal_slowdown,clocks_event_reasons.hw_power_brake_slowdown,clocks_event_reasons.sw_power_cap",
                        "--format=csv,noheader,nounits"
                    ]
                    res = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
                    if res.returncode == 0 and res.stdout.strip():
                        line = res.stdout.strip().splitlines()[0]
                        parts = [p.strip() for p in line.split(",")]
                        if len(parts) >= 5:
                            name = parts[0]
                            self._cached_gpu_name = name
                            self._cached_gpu_short = self._format_short_gpu_name(name)

                            def _safe_float(s: str) -> float:
                                try:
                                    return float(s)
                                except ValueError:
                                    return 0.0

                            def _safe_int(s: str) -> int:
                                try:
                                    return int(float(s))
                                except ValueError:
                                    return 0

                            thr_reasons: List[str] = []
                            if len(parts) >= 12:
                                reason_cols = (
                                    (parts[8], "thermal_hw"),
                                    (parts[9], "thermal_sw"),
                                    (parts[10], "power_brake"),
                                    (parts[11], "power_cap"),
                                )
                                for raw_flag, tag in reason_cols:
                                    if raw_flag.strip().lower() == "active":
                                        thr_reasons.append(tag)
                            self._cached_gpu_throttle_reasons = thr_reasons

                            nv_metrics = GPUMetrics(
                                available=True,
                                vendor="NVIDIA",
                                name=name,
                                short_name=self._cached_gpu_short,
                                runtime_state="Ativa",
                                temperature_c=_safe_float(parts[1]),
                                utilization_percent=_safe_int(parts[2]),
                                memory_used_mb=_safe_int(parts[3]),
                                memory_total_mb=_safe_int(parts[4]),
                                power_draw_w=_safe_float(parts[5]) if len(parts) >= 6 else 0.0,
                                clock_mhz=_safe_int(parts[6]) if len(parts) >= 7 else 0,
                                pstate=parts[7] if len(parts) >= 8 else "P0",
                                throttle_reasons=thr_reasons,
                            )
                            self._cached_nvidia_metrics = nv_metrics
                            return nv_metrics
                except Exception as e:
                    logger.debug("Falha no pkexec Wi-Fi power_save: %s", e)

                if self._cached_nvidia_metrics is not None:
                    return self._cached_nvidia_metrics

        # 3. Fallback DRM / HWMon para AMD Radeon (amdgpu) ou Intel (i915 / xe)
        drm_card = self.paths.igpu_drm_card
        if drm_card and os.path.exists(drm_card):
            dev_dir = os.path.join(drm_card, "device")
            uevent = self._read_file_text(os.path.join(dev_dir, "uevent")) or ""

            if "amdgpu" in uevent:
                busy = self._read_file_int(os.path.join(dev_dir, "gpu_busy_percent"), 0)
                vram_used = self._read_file_int(os.path.join(dev_dir, "mem_info_vram_used"), 0) // (1024 * 1024)
                vram_total = self._read_file_int(os.path.join(dev_dir, "mem_info_vram_total"), 0) // (1024 * 1024)
                temp_c = 0.0
                clock_mhz = 0
                power_w = 0.0
                for hm in glob.glob(os.path.join(dev_dir, "hwmon", "hwmon*")):
                    t_in = self._read_file_int(os.path.join(hm, "temp1_input"), 0)
                    if t_in > 0:
                        temp_c = t_in / 1000.0
                    f_in = self._read_file_int(os.path.join(hm, "freq1_input"), 0)
                    if f_in > 0:
                        clock_mhz = f_in // 1_000_000
                    p_in = self._read_file_int(os.path.join(hm, "power1_average"), 0)
                    if p_in > 0:
                        power_w = p_in / 1_000_000.0
                return GPUMetrics(
                    available=True,
                    vendor="AMD",
                    name="AMD Radeon Graphics",
                    short_name="GPU AMD Radeon",
                    runtime_state="Integrada / Ativa",
                    temperature_c=round(temp_c, 1),
                    utilization_percent=busy,
                    clock_mhz=clock_mhz,
                    memory_used_mb=vram_used,
                    memory_total_mb=vram_total,
                    power_draw_w=round(power_w, 1),
                    pstate="DPM"
                )

            if "i915" in uevent or "xe" in uevent:
                act_freq = self._read_file_int(os.path.join(drm_card, "gt_act_freq_mhz"), 0)
                if act_freq == 0:
                    act_freq = self._read_file_int(os.path.join(drm_card, "gt_cur_freq_mhz"), 0)
                max_freq = self._read_file_int(os.path.join(drm_card, "gt_max_freq_mhz"), 1300)
                util_pct = int(min(100, (act_freq / max_freq) * 100)) if max_freq > 0 else 0
                cpu_temp = 0.0
                if self.paths.cpu_temp_input:
                    cpu_temp = self._read_file_int(self.paths.cpu_temp_input, 0) / 1000.0
                return GPUMetrics(
                    available=True,
                    vendor="Intel",
                    name="Intel Integrated Graphics",
                    short_name="GPU Intel",
                    runtime_state="Integrada",
                    temperature_c=round(cpu_temp, 1),
                    utilization_percent=util_pct,
                    clock_mhz=act_freq,
                    memory_used_mb=0,
                    memory_total_mb=0,
                    power_draw_w=0.0,
                    pstate="GT"
                )

        return metrics

    def get_ram_metrics(self) -> RAMMetrics:
        vm = psutil.virtual_memory()
        ram_temp = 0.0
        if self.paths.ram_temp_input:
            ram_temp = self._read_file_int(self.paths.ram_temp_input, 0) / 1000.0
        return RAMMetrics(
            usage_percent=vm.percent,
            used_gb=round(vm.used / (1024 ** 3), 2),
            total_gb=round(vm.total / (1024 ** 3), 2),
            free_gb=round(vm.available / (1024 ** 3), 2),
            temperature_c=round(ram_temp, 1)
        )

    def get_storage_devices(self) -> List[StorageDevice]:
        """Detecta SSDs NVMe e SATA, capacidade usada/total e temperatura em °C."""
        devices: List[StorageDevice] = []
        nvme_temp = 0.0
        if self.paths.nvme_temp_input:
            nvme_temp = round(self._read_file_int(self.paths.nvme_temp_input, 0) / 1000.0, 1)

        partitions = psutil.disk_partitions(all=False)
        for blk_path in sorted(glob.glob("/sys/block/nvme*") + glob.glob("/sys/block/sd*")):
            bname = os.path.basename(blk_path)
            model = (
                self._read_file_text(os.path.join(blk_path, "device", "model"))
                or self._read_file_text(f"/sys/class/nvme/{bname[:5]}/model")
                or "Unidade SSD/NVMe"
            )
            sectors = self._read_file_int(os.path.join(blk_path, "size"), 0)
            raw_total_gb = round((sectors * 512) / (1024 ** 3), 1)
            if raw_total_gb <= 0:
                continue

            used_gb = 0.0
            total_gb = raw_total_gb
            pct = 0.0
            mount_label = f"/dev/{bname}"

            for p in partitions:
                if bname in p.device and os.path.exists(p.mountpoint):
                    try:
                        usage = psutil.disk_usage(p.mountpoint)
                        if usage.total > 1_000_000_000:
                            used_gb = round(usage.used / (1024 ** 3), 1)
                            total_gb = round(usage.total / (1024 ** 3), 1)
                            pct = round(usage.percent, 1)
                            mount_label = "/" if p.mountpoint in ("/", "/usr", "/etc", "/bin") else p.mountpoint
                            break
                    except Exception:
                        continue

            devices.append(StorageDevice(
                device_name=bname,
                model=model,
                mountpoint=mount_label,
                used_gb=used_gb,
                total_gb=total_gb,
                usage_percent=pct,
                temperature_c=nvme_temp if "nvme" in bname else 0.0
            ))

        if not devices:
            try:
                fallback_path = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
                usage = psutil.disk_usage(fallback_path)
                devices.append(StorageDevice(
                    device_name="nvme0n1",
                    model="SSD Principal",
                    mountpoint="/",
                    used_gb=round(usage.used / (1024 ** 3), 1),
                    total_gb=round(usage.total / (1024 ** 3), 1),
                    usage_percent=usage.percent,
                    temperature_c=nvme_temp
                ))
            except Exception:
                pass

        return devices

    def get_fan_metrics(self) -> FanMetrics:
        metrics = FanMetrics()
        if self.paths.fan_mode:
            metrics.ec_fan_mode = self._read_file_int(self.paths.fan_mode, default=-1)
        if self.paths.fan1_input:
            metrics.available = True
            rpm1 = self._read_file_int(self.paths.fan1_input, default=0)
            cands1 = list(getattr(self, "_fan1_candidates", []) or [])
            if rpm1 <= 0 and self.paths.fan1_input in cands1:
                for cand_p in cands1:
                    val = self._read_file_int(cand_p, default=0)
                    if val > 0:
                        rpm1 = val
                        self.paths.fan1_input = cand_p
                        break
            metrics.rpm = rpm1

            if self.paths.fan2_input:
                rpm2 = self._read_file_int(self.paths.fan2_input, default=0)
                cands2 = list(getattr(self, "_fan2_candidates", []) or [])
                if rpm2 <= 0 and self.paths.fan2_input in cands2:
                    for cand_p in cands2:
                        val = self._read_file_int(cand_p, default=0)
                        if val > 0:
                            rpm2 = val
                            self.paths.fan2_input = cand_p
                            break
                metrics.second_rpm = rpm2

            metrics.name = f"Refrigeração {self.system_info.laptop_line}"
            if metrics.rpm > 0 and metrics.second_rpm > 0:
                metrics.status_label = f"Fan 1: {metrics.rpm} RPM | Fan 2: {metrics.second_rpm} RPM"
            elif metrics.rpm > 0:
                metrics.status_label = f"{metrics.rpm} RPM (Ativa)"
            elif (
                self.features.fan_control
                and getattr(self, "_fan_fullspeed_path", None)
                and self._read_fan_fullspeed_state() == 1
            ):
                metrics.status_label = "Turbo Máximo (fan_fullspeed)"
            else:
                cpu_temp_c = 0.0
                if self.paths.cpu_temp_input:
                    cpu_temp_c = self._read_file_int(self.paths.cpu_temp_input, default=0) / 1000.0
                if cpu_temp_c >= 65.0 or (self._is_wmi_gamezone and cpu_temp_c >= 60.0):
                    metrics.status_label = "Controlada pelo EC (RPM indisponível)"
                else:
                    metrics.status_label = "0 RPM (Silencioso / EC Automático)"
        else:
            metrics.status_label = "Controlada pelo EC (Automática)"
        return metrics

    def get_battery_info(self) -> BatteryInfo:
        """
        Lê os detalhes elétricos reais de /sys/class/power_supply/BAT*/ (incluindo múltiplas baterias BAT0+BAT1).
        """
        info = BatteryInfo()
        if not self.paths.battery_dir:
            return info

        b_dir = self.paths.battery_dir
        extra_dirs = [d for d in (getattr(self.paths, "extra_battery_dirs", None) or []) if d and os.path.isdir(d)]
        bat_dirs = extra_dirs if (b_dir in extra_dirs and len(extra_dirs) > 1) else [b_dir]

        info.available = True
        info.battery_count = len(bat_dirs)
        info.status = self._read_file_text(os.path.join(b_dir, "status")) or "Unknown"
        info.manufacturer = self._read_file_text(os.path.join(b_dir, "manufacturer")) or "Lenovo"
        info.model_name = self._read_file_text(os.path.join(b_dir, "model_name")) or "BAT0"
        info.technology = self._read_file_text(os.path.join(b_dir, "technology")) or "Li-poly"

        total_e_now = 0
        total_e_full = 0
        total_e_des = 0
        total_p_uw = 0
        total_cycles = 0
        cap_weighted = 0.0
        v_list = []

        for d in bat_dirs:
            v_now = self._read_file_int(os.path.join(d, "voltage_now"), default=0)
            v_min = self._read_file_int(os.path.join(d, "voltage_min_design"), default=11500000)
            if v_now > 0:
                v_list.append(v_now)
            p_uw = self._read_file_int(os.path.join(d, "power_now"), default=0)
            if p_uw == 0:
                c_ua = self._read_file_int(os.path.join(d, "current_now"), default=0)
                if c_ua > 0 and v_now > 0:
                    p_uw = int((c_ua / 1_000_000.0) * (v_now / 1_000_000.0) * 1_000_000)
            total_p_uw += p_uw
            total_cycles += self._read_file_int(os.path.join(d, "cycle_count"), default=0)

            e_now = self._read_file_int(os.path.join(d, "energy_now"), default=0)
            e_full = self._read_file_int(os.path.join(d, "energy_full"), default=0)
            e_des = self._read_file_int(os.path.join(d, "energy_full_design"), default=0)
            if e_full == 0:
                c_now = self._read_file_int(os.path.join(d, "charge_now"), default=0)
                c_full = self._read_file_int(os.path.join(d, "charge_full"), default=0)
                c_des = self._read_file_int(os.path.join(d, "charge_full_design"), default=0)
                ref_v = (v_min or v_now or 11500000) / 1_000_000.0
                e_now = int(c_now * ref_v)
                e_full = int(c_full * ref_v)
                e_des = int(c_des * ref_v)
            total_e_now += e_now
            total_e_full += e_full
            total_e_des += e_des
            cap_d = self._read_file_int(os.path.join(d, "capacity"), default=0)
            cap_weighted += cap_d * max(1, e_full)
            if len(bat_dirs) > 1:
                st_d = (self._read_file_text(os.path.join(d, "status")) or "").strip()
                if st_d.lower() in ("charging", "discharging"):
                    info.status = st_d

        info.cycle_count = total_cycles
        info.voltage_v = round((sum(v_list) / len(v_list)) / 1_000_000.0, 2) if v_list else 0.0
        info.power_draw_w = round(total_p_uw / 1_000_000.0, 2)
        info.energy_now_wh = round(total_e_now / 1_000_000.0, 2)
        info.energy_full_wh = round(total_e_full / 1_000_000.0, 2)
        info.energy_design_wh = round(total_e_des / 1_000_000.0, 2)
        if len(bat_dirs) == 1:
            info.capacity_percent = self._read_file_int(os.path.join(b_dir, "capacity"), default=0)
        elif total_e_full > 0:
            info.capacity_percent = max(0, min(100, int(round((total_e_now / total_e_full) * 100.0))))
        else:
            info.capacity_percent = int(round(cap_weighted / len(bat_dirs)))

        if total_e_des > 0 and total_e_full > 0:
            health = (total_e_full / total_e_des) * 100.0
            info.health_percent = round(min(health, 100.0), 1)

        raw_bat_temp = self._read_file_int(os.path.join(b_dir, "temp"), default=0)
        temp_c = 0.0
        if raw_bat_temp > 0:
            temp_c = raw_bat_temp / 10.0
        else:
            # Tenta sensor hwmon real anexado diretamente ao nó da bateria (BAT*/hwmon/hwmon*/temp1_input)
            for h_temp in sorted(glob.glob(os.path.join(b_dir, "hwmon", "hwmon*", "temp1_input"))):
                mdeg = self._read_file_int(h_temp, default=0)
                if mdeg > 0:
                    temp_c = mdeg / 1000.0
                    break

        if 0.0 < temp_c < 120.0:
            info.temperature_available = True
            info.temperature_c = round(temp_c, 1)
        else:
            info.temperature_available = False
            info.temperature_c = 0.0

        info.ac_connected = (self._get_ac_online() == 1)
        info.conservation_mode_supported = self.features.conservation_mode
        if info.conservation_mode_supported:
            info.conservation_mode_active = self.get_conservation_mode()
        info.charge_threshold_supported = self.features.charge_threshold
        info.charge_stop_threshold = self.get_charge_stop_threshold()
        info.rapid_charge_supported = self.features.rapid_charge
        info.rapid_charge_active = self.get_rapid_charge()

        # Autonomia restante ou tempo estimado para carga completa
        st_low = info.status.lower().strip()
        if st_low == "discharging" and info.power_draw_w >= 1.0 and info.energy_now_wh > 0:
            mins = max(1, min(1800, int(round((info.energy_now_wh / info.power_draw_w) * 60.0))))
            info.estimated_minutes = mins
            hrs, rem_m = divmod(mins, 60)
            info.estimated_label = f"~{hrs}h {rem_m:02d}min restantes" if hrs > 0 else f"~{rem_m} min restantes"
        elif st_low == "charging" and info.power_draw_w >= 1.0 and info.energy_full_wh > 0:
            target_wh = (info.energy_full_wh * 0.80) if info.conservation_mode_active else info.energy_full_wh
            rem_wh = target_wh - info.energy_now_wh
            if rem_wh > 0.2:
                mins = max(1, min(600, int(round((rem_wh / info.power_draw_w) * 60.0))))
                info.estimated_minutes = mins
                hrs, rem_m = divmod(mins, 60)
                t_str = f"~{hrs}h {rem_m:02d}min" if hrs > 0 else f"~{rem_m} min"
                info.estimated_label = f"Carga ~80% em {t_str}" if info.conservation_mode_active else f"Carga completa em {t_str}"
            else:
                info.estimated_label = "Quase carregada"
        elif st_low in ("full", "not charging"):
            info.estimated_label = "Estável na tomada AC"

        return info


    # =========================================================================
    # ELITE 9: Controle de Economia de Energia de Rede (Wi-Fi Power Saving)
    # =========================================================================
    def _discover_wifi_interface(self) -> Optional[str]:
        """Identifica dinamicamente a interface Wi-Fi (wlan*/wlp*)."""
        for net_dir in sorted(glob.glob("/sys/class/net/*")):
            ifname = os.path.basename(net_dir)
            if ifname == "lo" or ifname.startswith(("docker", "veth", "br-", "virbr", "tun", "tap")):
                continue
            if os.path.isdir(os.path.join(net_dir, "wireless")) or os.path.isdir(os.path.join(net_dir, "phy80211")):
                return ifname
        return None

    def get_network_power_status(self, force: bool = False) -> NetworkPowerStatus:
        """Lê o estado real de economia de energia da placa Wi-Fi com cache seguro de 5s."""
        now = time.time()
        if not force and self._cached_net_power_status is not None and (now - self._last_net_power_status_time < 5.0):
            return self._cached_net_power_status

        status = NetworkPowerStatus()
        wifi_if = self._discover_wifi_interface()

        if wifi_if:
            status.wifi_available = True
            status.wifi_iface = wifi_if
            uev = self._read_file_text(f"/sys/class/net/{wifi_if}/device/uevent") or ""
            for line in uev.splitlines():
                if line.startswith("DRIVER="):
                    status.wifi_driver = line.split("=", 1)[1].strip()
                    break

            # Verificar via 'iw dev <iface> get power_save'
            ps_detected = False
            if shutil.which("iw"):
                try:
                    res = subprocess.run(
                        ["iw", "dev", wifi_if, "get", "power_save"],
                        capture_output=True, text=True, timeout=1.0
                    )
                    if res.returncode == 0 and res.stdout:
                        out_low = res.stdout.lower()
                        if "power save: on" in out_low:
                            status.wifi_power_save_on = True
                            ps_detected = True
                        elif "power save: off" in out_low:
                            status.wifi_power_save_on = False
                            ps_detected = True
                except Exception as e:
                    logger.debug("Falha no pkexec Wi-Fi power_save: %s", e)

            if not ps_detected:
                pm_ctrl = self._read_file_text(f"/sys/class/net/{wifi_if}/device/power/control")
                if pm_ctrl:
                    status.wifi_power_save_on = (pm_ctrl.strip() == "auto")
                else:
                    status.wifi_power_save_on = not bool(self.settings.get("wifi_low_latency_gaming", False))

        self._cached_net_power_status = status
        self._last_net_power_status_time = now
        return status

    def set_wifi_power_saving(self, enable_saving: bool, allow_elevation: bool = True) -> Tuple[bool, str]:
        """
        Ativa ou desativa a Economia de Energia do Wi-Fi:
        - enable_saving = False -> Modo Jogos Online (Power Save OFF / Baixa Latência / Zero Packet Loss)
        - enable_saving = True  -> Modo Economia de Bateria (Power Save ON / Runtime PM auto)
        Suporta 'iw' no kernel e persistência no NetworkManager via 'nmcli' (802-11-wireless.powersave).
        """
        self._cached_net_power_status = None
        self._last_net_power_status_time = 0.0
        wifi_if = self._discover_wifi_interface()
        if not wifi_if:
            return False, "Nenhuma interface Wi-Fi detectada neste sistema."

        state_word = "on" if enable_saving else "off"
        pm_word = "auto" if enable_saving else "on"
        pm_path = f"/sys/class/net/{wifi_if}/device/power/control"
        has_iw = bool(shutil.which("iw"))
        has_nmcli = bool(shutil.which("nmcli"))

        iw_ok = False
        if has_iw:
            try:
                res = subprocess.run(
                    ["iw", "dev", wifi_if, "set", "power_save", state_word],
                    capture_output=True, text=True, timeout=3
                )
                if res.returncode == 0:
                    iw_ok = True
            except Exception:
                pass

        # NetworkManager sobrescreve 'iw set power_save' ao reconectar; ajusta também o perfil ativo se disponível
        nmcli_ok = False
        if has_nmcli:
            try:
                res_nm = subprocess.run(
                    ["nmcli", "-t", "-f", "NAME,DEVICE", "connection", "show", "--active"],
                    capture_output=True, text=True, timeout=2
                )
                if res_nm.returncode == 0:
                    conn_name = ""
                    for line in res_nm.stdout.splitlines():
                        if ":" in line:
                            c_name, c_dev = line.rsplit(":", 1)
                            clean_conn = c_name.replace("\\:", ":").strip()
                            if c_dev.strip() == wifi_if and clean_conn:
                                conn_name = clean_conn
                                break
                    if conn_name:
                        nm_ps_val = "3" if enable_saving else "2"
                        res_mod = subprocess.run(
                            ["nmcli", "connection", "modify", conn_name, "802-11-wireless.powersave", nm_ps_val],
                            capture_output=True, text=True, timeout=3
                        )
                        if res_mod.returncode == 0:
                            nmcli_ok = True
            except Exception:
                pass

        sysfs_ok = False
        if os.path.exists(pm_path) and os.access(pm_path, os.W_OK):
            sysfs_ok, _ = PermissionsManager.write_sysfs_value(pm_path, pm_word, allow_elevation=allow_elevation)

        if allow_elevation and ((has_iw and not iw_ok) or (not has_iw and not sysfs_ok and not nmcli_ok)) and shutil.which("pkexec"):
            cmds = []
            if has_iw and not iw_ok:
                cmds.append(f"iw dev {shlex.quote(wifi_if)} set power_save {shlex.quote(state_word)}")
            if not sysfs_ok and os.path.exists(pm_path):
                cmds.append(f"printf '%s' {shlex.quote(pm_word)} > {shlex.quote(pm_path)} && chmod 0666 {shlex.quote(pm_path)}")
            if cmds:
                try:
                    res = subprocess.run(
                        ["pkexec", "sh", "-c", " && ".join(cmds)],
                        capture_output=True, text=True, timeout=60
                    )
                    if res.returncode == 0:
                        if has_iw:
                            iw_ok = True
                        sysfs_ok = True
                except Exception as e:
                    logger.debug("Falha no pkexec Wi-Fi power_save: %s", e)

        if has_iw and not iw_ok:
            if not allow_elevation and nmcli_ok:
                pass  # Em background (Auto-Switch Jogos), configuração via NetworkManager basta sem pedir senha
            else:
                return False, f"Permissão necessária para alterar o Power Save do Wi-Fi ({wifi_if}) via iw."
        if not has_iw and not sysfs_ok and not nmcli_ok:
            return False, f"Sem permissão de escrita em {pm_path}."

        self.settings.set("wifi_low_latency_gaming", not enable_saving)
        mode_desc = (
            f"Economia de Energia Wi-Fi ({wifi_if}) ATIVADA (Ideal para bateria)"
            if enable_saving
            else f"Modo Jogos Online ({wifi_if}) ATIVADO: Power Save OFF para latência mínima"
        )
        return True, mode_desc

    # =========================================================================
    # ELITE 10: Monitor de Ciclo de Vida e Alertas Inteligentes da Bateria
    # =========================================================================
    def get_battery_lifecycle_status(self) -> Dict[str, Any]:
        """Avalia o estado do ciclo de vida químico, desgaste em % e saúde térmica da bateria."""
        bat = self.get_battery_info()
        wear_pct = round(max(0.0, 100.0 - bat.health_percent), 1)
        cycles = bat.cycle_count

        if bat.health_percent >= 92.0 and cycles < 250:
            badge = "EXCELENTE"
            color = "#2fe08c"
            recommendation = "Células de Lítio em estado ideal. Mantenha o Modo de Conservação (80%) ativo na tomada."
        elif bat.health_percent >= 82.0:
            badge = "SAUDÁVEL"
            color = "#00d2ff"
            recommendation = "Desgaste natural esperado para o número de ciclos. Evite descargas abaixo de 10%."
        elif bat.health_percent >= 70.0:
            badge = "DESGASTE MODERADO"
            color = "#ff9f0a"
            recommendation = "Capacidade química reduzida. Priorize o Modo de Conservação e evite calor acima de 42°C."
        else:
            badge = "SUBSTITUIÇÃO RECOMENDADA"
            color = "#ff3b30"
            recommendation = "Vida útil avançada atingida. Considere calibrar ou substituir a bateria."

        return {
            "badge": badge,
            "color": color,
            "wear_percent": wear_pct,
            "health_percent": bat.health_percent,
            "cycle_count": cycles,
            "temperature_c": bat.temperature_c,
            "temperature_available": bool(bat.temperature_available),
            "recommendation": recommendation,
        }

    def get_battery_alert_settings(self) -> Dict[str, Any]:
        return {
            "alerts_enabled": bool(self.settings.get("battery_alerts_enabled", True)),
            "alert_80_enabled": bool(self.settings.get("battery_80_alert_enabled", True)),
            "temp_alert_enabled": bool(self.settings.get("battery_temp_alert_enabled", True)),
            "temp_threshold_c": float(self.settings.get("battery_temp_alert_c", 42.0)),
        }

    def set_battery_alert_settings(
        self,
        alerts_enabled: bool,
        alert_80_enabled: bool,
        temp_threshold_c: float,
        temp_alert_enabled: Optional[bool] = None,
    ) -> None:
        if temp_alert_enabled is None:
            temp_alert_enabled = bool(alerts_enabled)
        a80 = bool(alert_80_enabled)
        atemp = bool(temp_alert_enabled)
        self.settings.set("battery_80_alert_enabled", a80)
        self.settings.set("battery_temp_alert_enabled", atemp)
        self.settings.set("battery_alerts_enabled", bool(alerts_enabled or a80 or atemp))
        self.settings.set("battery_temp_alert_c", round(max(36.0, min(52.0, float(temp_threshold_c))), 1))

    def check_battery_smart_alerts(self, force_test: bool = False) -> List[Dict[str, str]]:
        """
        Monitora silenciosamente em segundo plano a carga e a temperatura real da bateria.
        Dispara alertas estruturados para a bandeja do KDE Plasma / notify-send quando:
        1. A bateria atinge o limite de 80% do Modo de Conservação.
        2. A temperatura real da bateria ultrapassa o limite seguro (ex: 42°C) durante jogos na tomada.
        """
        alerts: List[Dict[str, str]] = []
        bat = self.get_battery_info()
        if not bat.available:
            return alerts

        cfg = self.get_battery_alert_settings()
        if force_test:
            life = self.get_battery_lifecycle_status()
            temp_txt = f"Temp: {bat.temperature_c:.1f}°C" if bat.temperature_available else "Temp: Sensor N/A"
            alerts.append({
                "title": "Ducksvantage • Monitor Inteligente da Bateria",
                "message": (
                    f"Carga: {bat.capacity_percent}% ({'Conservação 80%' if bat.conservation_mode_active else '100%'}) • "
                    f"{temp_txt} • Saúde: {bat.health_percent:.1f}% ({life['badge']})"
                ),
                "urgency": "normal",
            })
            return alerts

        # Resetar flag de 80% se descarregou abaixo de 75% ou desconectou da tomada
        if bat.capacity_percent < 75 or not bat.ac_connected:
            self._alerted_80_this_session = False

        # 1. Alerta de Limite do Modo de Conservação (80%)
        if (
            cfg["alert_80_enabled"]
            and bat.ac_connected
            and bat.conservation_mode_active
            and (bat.status or "").strip().lower() != "discharging"
            and 79 <= bat.capacity_percent <= 81
            and not self._alerted_80_this_session
        ):
            self._alerted_80_this_session = True
            alerts.append({
                "title": "Limite de Conservação Atingido (80%)",
                "message": (
                    f"A bateria atingiu {bat.capacity_percent}%. O carregamento foi pausado pelo EC "
                    "para proteger os ciclos químicos (Energia direta via AC)."
                ),
                "urgency": "normal",
            })

        # 2. Alerta de Temperatura Elevada da Bateria (somente com termistor real presente)
        now_ts = datetime.datetime.now().timestamp()
        threshold_c = cfg["temp_threshold_c"]
        if (
            cfg["temp_alert_enabled"]
            and bat.temperature_available
            and bat.temperature_c >= threshold_c
            and (now_ts - self._last_temp_alert_ts) > 300.0
        ):
            self._last_temp_alert_ts = now_ts
            alerts.append({
                "title": f"Alerta Térmico da Bateria ({bat.temperature_c:.1f}°C)",
                "message": (
                    f"A temperatura da bateria atingiu {bat.temperature_c:.1f}°C (Limite: {threshold_c:.0f}°C). "
                    "Recomendado ativar o Modo de Conservação ou elevar a curva de ventoinhas."
                ),
                "urgency": "critical",
            })

        return alerts

    def get_active_writable_paths(self) -> List[str]:
        candidates = [
            self.paths.platform_profile,
            self.paths.conservation_mode,
            self.paths.charge_end_threshold,
            self.paths.charge_start_threshold,
            self.paths.rapid_charge,
            self.paths.charge_types,
            self.paths.fn_lock,
            self.paths.usb_charging,
            self.paths.camera_power,
            self.paths.touchpad,
            getattr(self, "_fan_fullspeed_path", None),
            self.paths.hwmon_pwm1,
            self.paths.hwmon_pwm1_enable,
            self.paths.kbd_backlight,
            self.paths.backlight_brightness,
            self.paths.cpu_turbo_intel,
            self.paths.cpu_turbo_amd,
            self.paths.cpu_governor,
            "/sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference",
            self.paths.rapl_pl1,
            self.paths.rapl_pl2,
            self.paths.rapl_mmio_pl1,
            self.paths.rapl_mmio_pl2,
            self.paths.nvidia_pci_power_control,
            self.paths.lcd_overdrive,
            self.paths.gpu_mode,
        ]
        if self.paths.lenovo_wmi_attr_dir and os.path.isdir(self.paths.lenovo_wmi_attr_dir):
            for cv in sorted(glob.glob(os.path.join(self.paths.lenovo_wmi_attr_dir, "*", "current_value"))):
                candidates.append(cv)
        return [p for p in candidates if p is not None and os.path.exists(p)]

    def has_full_write_permissions(self) -> bool:
        essential = [p for p in (self.paths.platform_profile, self.paths.conservation_mode) if p and os.path.exists(p)]
        if not essential:
            return True
        all_ok, _ = PermissionsManager.check_system_permissions(essential)
        return all_ok

    # -------------------------------------------------------------------------
    # Inicialização Automática Universal (Padrão XDG Autostart freedesktop.org)
    # -------------------------------------------------------------------------
    def get_autostart_desktop_path(self) -> str:
        """Retorna o caminho padrão XDG Autostart (~/.config/autostart/ducksvantage.desktop)."""
        xdg_config = os.environ.get("XDG_CONFIG_HOME", "").strip()
        if not xdg_config:
            xdg_config = os.path.expanduser("~/.config")
        return os.path.join(xdg_config, "autostart", "ducksvantage.desktop")

    def get_autostart_enabled(self) -> bool:
        """Verifica se o arquivo de inicialização automática existe e está habilitado."""
        desktop_path = self.get_autostart_desktop_path()
        if not os.path.isfile(desktop_path):
            return False
        try:
            with open(desktop_path, "r", encoding="utf-8") as f:
                content = f.read()
            if re.search(r"(?m)^\s*Hidden\s*=\s*true\s*$", content, re.IGNORECASE):
                return False
            if re.search(r"(?m)^\s*X-GNOME-Autostart-enabled\s*=\s*false\s*$", content, re.IGNORECASE):
                return False
            return True
        except OSError:
            return True

    def set_autostart_enabled(self, enabled: bool) -> Tuple[bool, str]:
        """
        Gerencia a inicialização automática com o sistema via especificação XDG Autostart
        (~/.config/autostart/ducksvantage.desktop), compatível com KDE Plasma, GNOME, XFCE,
        Cinnamon, MATE, LXQt e gerenciadores de sessão em qualquer distribuição Linux.
        """
        desktop_path = self.get_autostart_desktop_path()
        autostart_dir = os.path.dirname(desktop_path)

        if not enabled:
            try:
                if os.path.exists(desktop_path):
                    os.remove(desktop_path)
                return True, f"Inicialização automática desativada ({desktop_path} removido)."
            except OSError as e:
                return False, f"Erro ao remover o arquivo de autostart: {e}"

        try:
            os.makedirs(autostart_dir, exist_ok=True)
            project_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            main_py = os.path.join(project_dir, "main.py")
            icon_path = os.path.join(project_dir, "assets", "app_icon.svg")
            python_bin = sys.executable or shutil.which("python3") or "/usr/bin/python3"

            appimage_path = os.environ.get("APPIMAGE", "").strip()
            if appimage_path and os.path.isfile(appimage_path):
                exec_line = f'"{appimage_path}" --minimized'
                icon_line = "ducksvantage"
                work_dir = os.path.dirname(appimage_path)
            elif getattr(sys, "frozen", False):
                exec_line = f'"{sys.executable}" --minimized'
                icon_line = "ducksvantage"
                work_dir = os.path.dirname(sys.executable)
            elif project_dir == "/opt/ducksvantage" and os.path.exists("/usr/bin/ducksvantage"):
                exec_line = "/usr/bin/ducksvantage --minimized"
                icon_line = "ducksvantage"
                work_dir = "/opt/ducksvantage"
            else:
                exec_line = f'"{python_bin}" "{main_py}" --minimized'
                icon_line = icon_path
                work_dir = project_dir

            desktop_content = (
                "[Desktop Entry]\n"
                "Version=1.0\n"
                "Type=Application\n"
                "Name=Ducksvantage\n"
                "GenericName=Lenovo Hardware & Power Control\n"
                "GenericName[pt_BR]=Controle de Hardware e Energia Lenovo\n"
                "Comment=Start Ducksvantage minimized in system tray (Fn+Q OSD & Game Auto-Switch)\n"
                "Comment[pt_BR]=Inicia o Ducksvantage minimizado na bandeja do sistema (OSD Fn+Q e Auto-Switch)\n"
                f"Exec={exec_line}\n"
                f"Icon={icon_line}\n"
                f"Path={work_dir}\n"
                "Terminal=false\n"
                "Categories=System;Settings;HardwareSettings;Utility;Qt;\n"
                "Keywords=Lenovo;Legion;LOQ;IdeaPad;Vantage;Battery;Thermal;Performance;Max-Power;Ducksvantage;\n"
                "StartupNotify=false\n"
                "StartupWMClass=Ducksvantage\n"
                "X-GNOME-Autostart-enabled=true\n"
                "X-KDE-autostart-after=panel\n"
                "X-MATE-Autostart-enabled=true\n"
                "X-LXQt-Need-Tray=true\n"
            )

            with open(desktop_path, "w", encoding="utf-8") as f:
                f.write(desktop_content)
            os.chmod(desktop_path, 0o644)
            return True, f"Inicialização automática configurada em {desktop_path}"
        except OSError as e:
            return False, f"Erro ao criar o arquivo de autostart: {e}"

