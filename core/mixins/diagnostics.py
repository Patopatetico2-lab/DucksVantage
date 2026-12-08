"""
Mixin de Verificação de Saúde do Sistema e de Jogos + Reparo em 1 Clique (core/mixins/diagnostics.py).
Diagnostica e corrige automaticamente problemas reais em notebooks Lenovo Linux:
  - GPU NVIDIA travada em 20W / 25W (nvidia-powerd, SBIOS/EC AC reset, WMI cTGP/PPAB, nvidia-smi -pl/-rgc)
  - CPU limitada por RAPL / RAPL-MMIO (ex.: MMIO preso em 25W), Turbo Boost desligado ou governor quebrando PPD
  - Sincronização App <-> power-profiles-daemon (GNOME / KDE)
  - Modo Viagem deixado ativo na tomada ou GPU presa em D3cold
  - Jogo rodando na placa integrada (Intel/AMD) em vez da GPU dedicada NVIDIA
  - Superaquecimento (Thermal Throttling), falta de RAM/VRAM e falhas recentes no journalctl (OOM, NVIDIA Xid, crash)
"""

import datetime
import glob
import os
import re
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

import psutil

from core.permissions import PermissionsManager

STEAM_NVIDIA_LAUNCH_CMD = (
    "__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia "
    "__VK_LAYER_NV_optimus=NVIDIA_only %command%"
)


class DiagnosticsHealthMixin:
    """Motor de diagnóstico amigável e correção em 1 clique para Sistema e Jogos."""

    # -------------------------------------------------------------------------
    # Leitores auxiliares seguros (não travam a UI e funcionam em mock/offscreen)
    # -------------------------------------------------------------------------
    def _query_systemd_service_state(self, service_name: str) -> str:
        """Retorna estado de um serviço systemd ('active', 'inactive', 'failed', 'not-found' ou 'unknown')."""
        if not shutil.which("systemctl"):
            return "unknown"
        try:
            res = subprocess.run(
                ["systemctl", "is-active", service_name],
                capture_output=True, text=True, timeout=2.0,
            )
            state = (res.stdout or res.stderr or "").strip().lower()
            if state in ("active", "activating"):
                return "active"
            if state in ("failed",):
                return "failed"
            # Verifica se o unit file existe no sistema
            chk = subprocess.run(
                ["systemctl", "list-unit-files", service_name],
                capture_output=True, text=True, timeout=2.0,
            )
            if service_name in (chk.stdout or ""):
                return state or "inactive"
            return "not-found"
        except Exception:
            return "unknown"

    def _query_ppd_active_profile(self) -> Optional[str]:
        """Consulta o perfil ativo no power-profiles-daemon (GNOME/KDE) sem alterar nada."""
        try:
            import dbus
            bus = dbus.SystemBus()
            for svc, obj_path, iface_name in (
                ("org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles", "org.freedesktop.UPower.PowerProfiles"),
                ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles", "net.hadess.PowerProfiles"),
            ):
                try:
                    proxy = bus.get_object(svc, obj_path)
                    props = dbus.Interface(proxy, "org.freedesktop.DBus.Properties")
                    return str(props.Get(iface_name, "ActiveProfile")).strip().lower()
                except Exception:
                    continue
        except Exception:
            pass
        if shutil.which("powerprofilesctl"):
            try:
                res = subprocess.run(["powerprofilesctl", "get"], capture_output=True, text=True, timeout=1.5)
                if res.returncode == 0 and res.stdout.strip():
                    return res.stdout.strip().lower()
            except Exception:
                pass
        return None

    def _query_nvidia_power_diagnostics(self) -> Dict[str, Any]:
        """
        Inspeciona limites reais de potência (Current / Default / Max Power Limit),
        P-State, clock e motivos de limitação da GPU NVIDIA sem acordar D3cold se suspensa.
        """
        info: Dict[str, Any] = {
            "present": bool(self.nvidia_available or self.paths.nvidia_drm_card),
            "suspended_d3cold": False,
            "name": getattr(self, "_cached_gpu_name", "") or "GPU NVIDIA",
            "power_draw_w": 0.0,
            "current_limit_w": 0.0,
            "default_limit_w": 0.0,
            "max_limit_w": 0.0,
            "clock_mhz": 0,
            "pstate": "",
            "temp_c": 0.0,
            "vram_used_mb": 0,
            "vram_total_mb": 0,
            "util_pct": 0,
            "throttle_reasons": [],
            "powerd_state": "unknown",
        }
        if not info["present"]:
            return info

        info["powerd_state"] = self._query_systemd_service_state("nvidia-powerd.service")

        if self.paths.nvidia_drm_card:
            rt_path = os.path.join(self.paths.nvidia_drm_card, "device", "power", "runtime_status")
            rt_status = (self._read_file_text(rt_path) or "active").lower()
            if "suspend" in rt_status:
                info["suspended_d3cold"] = True
                return info

        gpu_m = self.get_gpu_metrics()
        if gpu_m.available and gpu_m.vendor == "NVIDIA":
            info["name"] = gpu_m.name or info["name"]
            info["power_draw_w"] = float(gpu_m.power_draw_w or 0.0)
            info["clock_mhz"] = int(gpu_m.clock_mhz or 0)
            info["pstate"] = str(gpu_m.pstate or "")
            info["temp_c"] = float(gpu_m.temperature_c or 0.0)
            info["vram_used_mb"] = int(gpu_m.memory_used_mb or 0)
            info["vram_total_mb"] = int(gpu_m.memory_total_mb or 0)
            info["util_pct"] = int(gpu_m.utilization_percent or 0)
            info["throttle_reasons"] = list(gpu_m.throttle_reasons or [])

        # Tentar ler limites de energia via pynvml (instantâneo)
        if getattr(self, "_nvml_initialized", False):
            try:
                from core.mixins.telemetry_battery import pynvml as _pynvml
                if _pynvml is not None:
                    h = _pynvml.nvmlDeviceGetHandleByIndex(0)
                    try:
                        info["current_limit_w"] = round(_pynvml.nvmlDeviceGetEnforcedPowerLimit(h) / 1000.0, 1)
                    except Exception:
                        try:
                            info["current_limit_w"] = round(_pynvml.nvmlDeviceGetPowerManagementLimit(h) / 1000.0, 1)
                        except Exception:
                            pass
                    try:
                        info["default_limit_w"] = round(_pynvml.nvmlDeviceGetPowerManagementDefaultLimit(h) / 1000.0, 1)
                    except Exception:
                        pass
                    try:
                        _mn, mx = _pynvml.nvmlDeviceGetPowerManagementLimitConstraints(h)
                        info["max_limit_w"] = round(mx / 1000.0, 1)
                    except Exception:
                        pass
            except Exception:
                pass

        # Fallback via nvidia-smi -q -d POWER caso pynvml não tenha retornado limites
        if info["current_limit_w"] <= 0 and shutil.which("nvidia-smi"):
            try:
                res = subprocess.run(
                    ["nvidia-smi", "-q", "-d", "POWER"],
                    capture_output=True, text=True, timeout=2.5,
                )
                if res.returncode == 0:
                    txt = res.stdout or ""
                    def _extract_w(pattern: str) -> float:
                        m = re.search(pattern, txt, re.IGNORECASE)
                        if m:
                            try:
                                return round(float(m.group(1)), 1)
                            except ValueError:
                                pass
                        return 0.0
                    cur_w = _extract_w(r"Current Power Limit\s*:\s*([\d\.]+)\s*W")
                    if cur_w <= 0:
                        cur_w = _extract_w(r"Enforced Power Limit\s*:\s*([\d\.]+)\s*W")
                    def_w = _extract_w(r"Default Power Limit\s*:\s*([\d\.]+)\s*W")
                    max_w = _extract_w(r"Max Power Limit\s*:\s*([\d\.]+)\s*W")
                    if cur_w > 0:
                        info["current_limit_w"] = cur_w
                    if def_w > 0:
                        info["default_limit_w"] = def_w
                    if max_w > 0:
                        info["max_limit_w"] = max_w
            except Exception:
                pass

        return info

    def _read_wmi_power_anomalies(self) -> List[Dict[str, Any]]:
        """Verifica se atributos Lenovo WMI Other (cTGP, PPAB, AC Offset) estão abaixo do padrão."""
        anomalies: List[Dict[str, Any]] = []
        wmi_dir = self.paths.lenovo_wmi_attr_dir
        if not wmi_dir or not os.path.isdir(wmi_dir):
            return anomalies

        watched = (
            ("gpu_nv_ctgp", "Potência Base da GPU (cTGP)", "W"),
            ("gpu_nv_ppab", "Dynamic Boost da GPU (PPAB)", "W"),
            ("gpu_nv_ac_offset", "Offset de Energia AC da GPU", "W"),
            ("gpu_temp", "Limite Térmico da GPU", "°C"),
        )
        for attr_id, label, unit in watched:
            adir = os.path.join(wmi_dir, attr_id)
            cur_p = os.path.join(adir, "current_value")
            def_p = os.path.join(adir, "default_value")
            if not (os.path.exists(cur_p) and os.path.exists(def_p)):
                continue
            cur_v = self._read_file_int(cur_p, default=-1)
            def_v = self._read_file_int(def_p, default=-1)
            if cur_v >= 0 and def_v > 0 and cur_v < (def_v - 5):
                anomalies.append({
                    "attr_id": attr_id,
                    "label": label,
                    "current": cur_v,
                    "default": def_v,
                    "unit": unit,
                })
        return anomalies

    def _read_rapl_mmio_limits(self) -> Tuple[int, int]:
        """Retorna (mmio_pl1_w, mmio_pl2_w) se disponíveis em intel-rapl-mmio, ou (0, 0)."""
        p1 = self.paths.rapl_mmio_pl1
        p2 = self.paths.rapl_mmio_pl2
        if not p1 or not os.path.exists(p1):
            return 0, 0
        pl1_w = self._read_file_int(p1, default=0) // 1_000_000
        pl2_w = (self._read_file_int(p2, default=0) // 1_000_000) if (p2 and os.path.exists(p2)) else 0
        return int(pl1_w), int(pl2_w)

    def _scan_recent_crash_logs(self) -> List[Dict[str, str]]:
        """
        Analisa rapidamente o journalctl dos últimos 20 minutos atrás de causas comuns
        de travamento ou queda de FPS em jogos (OOM, NVIDIA Xid, Dynamic Boost, Segfault).
        """
        findings: List[Dict[str, str]] = []
        if not shutil.which("journalctl"):
            return findings
        try:
            res = subprocess.run(
                ["journalctl", "--since", "20 min ago", "-p", "err..crit", "--no-pager", "-n", "120"],
                capture_output=True, text=True, timeout=2.5,
            )
            text = res.stdout or ""
            if not text.strip():
                return findings

            low = text.lower()
            if "out of memory" in low or "oom-kill" in low or "killed process" in low:
                findings.append({
                    "tag": "oom",
                    "severity": "error",
                    "title": "Falta de Memória RAM (OOM Killer)",
                    "desc": "O sistema fechou um programa/jogo nos últimos 20 minutos por esgotar a memória RAM. Feche abas do navegador ou apps pesados antes de jogar.",
                    "fix_id": "",
                })
            if "nvrm: xid" in low or "gpu has fallen off the bus" in low or "nvidia-modeset: error" in low:
                m_xid = re.search(r"NVRM:\s*Xid[^\n]{0,80}", text, re.IGNORECASE)
                sample = m_xid.group(0).strip() if m_xid else "Erro crítico NVRM/Xid detectado"
                findings.append({
                    "tag": "nvidia_xid",
                    "severity": "error",
                    "title": "Erro Crítico no Driver/GPU NVIDIA (Xid)",
                    "desc": f"Falha recente na placa de vídeo ({sample}). Pode ser causada por falta de energia, superaquecimento ou driver instável.",
                    "fix_id": "fix_gpu_power_20w",
                })
            if "disable dynamic boost" in low or "platformrequesthandler failed" in low:
                findings.append({
                    "tag": "sbios_dynamic_boost",
                    "severity": "warn",
                    "title": "Falha no Dynamic Boost da GPU (nvidia-powerd)",
                    "desc": "O firmware Lenovo sinalizou falha ao comunicar o orçamento de energia da GPU. Isso pode travar a placa de vídeo em baixa potência (20W–35W).",
                    "fix_id": "fix_gpu_power_20w",
                })
            if "dumped core" in low or "sigsegv" in low or "segfault" in low:
                findings.append({
                    "tag": "segfault",
                    "severity": "warn",
                    "title": "Fechamento Inesperado de Aplicativo/Jogo (Crash)",
                    "desc": "Um processo encerrou por falha de memória (segfault/coredump) recentemente. Se ocorrer com Proton/Steam, teste trocar a versão do Proton ou verificar integridade dos arquivos.",
                    "fix_id": "",
                })
        except Exception:
            pass
        return findings

    @staticmethod
    def _build_check_item(
        check_id: str,
        title: str,
        status: str,
        summary: str,
        detail: str = "",
        fix_id: str = "",
        fix_label: str = "",
    ) -> Dict[str, str]:
        return {
            "id": check_id,
            "title": title,
            "status": status,
            "summary": summary,
            "detail": detail,
            "fix_id": fix_id,
            "fix_label": fix_label,
        }

    # -------------------------------------------------------------------------
    # 1. Verificação Completa do Sistema
    # -------------------------------------------------------------------------
    def run_system_health_check(self) -> Dict[str, Any]:
        """
        Executa uma verificação completa do notebook para detectar e corrigir problemas como:
        GPU travada em 20W, CPU limitada em 25W (RAPL-MMIO), Turbo desligado, dessincronização
        com GNOME/KDE, superaquecimento, Modo Viagem na tomada e permissões UDEV.
        """
        checks: List[Dict[str, str]] = []
        ac_online = (self._get_ac_online() == 1)
        eco_on = bool(self.get_eco_travel_mode())
        active_prof = self.normalize_profile(self.get_platform_profile()) if self.features.platform_profile else "balanced"

        # 1) Placa de Vídeo NVIDIA & Anti-Trava de 20W
        nv = self._query_nvidia_power_diagnostics()
        if nv["present"]:
            if nv["suspended_d3cold"]:
                if eco_on:
                    checks.append(self._build_check_item(
                        "gpu_power_cap",
                        "Placa de Vídeo (GPU NVIDIA)",
                        "ok",
                        "GPU em repouso econômico (D3cold) porque o Modo Viagem está ativo.",
                        f"{nv['name']} • Estado PCIe: D3cold",
                    ))
                else:
                    checks.append(self._build_check_item(
                        "gpu_power_cap",
                        "Placa de Vídeo (GPU NVIDIA)",
                        "ok",
                        "GPU em repouso econômico (Optimus). Ela liga automaticamente ao abrir jogos.",
                        f"{nv['name']} • Se quiser testar agora, clique em 'Acordar GPU'.",
                        fix_id="wake_gpu",
                        fix_label="Acordar GPU",
                    ))
            else:
                cur_lim = nv["current_limit_w"]
                def_lim = nv["default_limit_w"]
                max_lim = nv["max_limit_w"]
                powerd = nv["powerd_state"]
                thr = nv["throttle_reasons"]
                lim_detail = (
                    f"{nv['name']} • Limite atual: {cur_lim:.0f}W "
                    f"(Padrão: {def_lim:.0f}W | Máx: {max_lim:.0f}W) • "
                    f"Consumo: {nv['power_draw_w']:.1f}W • nvidia-powerd: {powerd}"
                )

                gpu_stuck_low = (
                    ac_online
                    and not eco_on
                    and cur_lim > 0
                    and (
                        cur_lim <= 30.0
                        or (def_lim >= 35.0 and cur_lim < (def_lim - 8.0))
                    )
                )
                power_brake_stuck = (
                    ac_online
                    and not eco_on
                    and ("power_brake" in thr)
                )
                powerd_down = powerd in ("inactive", "failed")

                if gpu_stuck_low or power_brake_stuck:
                    checks.append(self._build_check_item(
                        "gpu_power_cap",
                        "Placa de Vídeo (Trava de Potência Detectada!)",
                        "error",
                        (
                            f"Sua placa de vídeo está limitada a apenas {cur_lim:.0f}W na tomada! "
                            "Isso causa quedas severas de FPS (bug comum de energia 20W no Linux)."
                        ),
                        lim_detail,
                        fix_id="fix_gpu_power_20w",
                        fix_label="Destravar GPU (Corrigir 20W)",
                    ))
                elif powerd_down:
                    checks.append(self._build_check_item(
                        "gpu_power_cap",
                        "Serviço de Potência NVIDIA (nvidia-powerd)",
                        "warn",
                        "O serviço nvidia-powerd (Dynamic Boost) está parado. Sem ele a GPU pode ficar presa em potência baixa (20W–35W).",
                        lim_detail,
                        fix_id="fix_gpu_power_20w",
                        fix_label="Reiniciar nvidia-powerd",
                    ))
                else:
                    checks.append(self._build_check_item(
                        "gpu_power_cap",
                        "Placa de Vídeo (Potência & Clocks)",
                        "ok",
                        "A placa de vídeo NVIDIA está operando com limite de potência saudável.",
                        lim_detail,
                    ))

        # 2) Limites de Energia Lenovo WMI (cTGP / PPAB / AC Offset)
        wmi_anoms = self._read_wmi_power_anomalies()
        if wmi_anoms:
            desc_list = ", ".join(
                f"{a['label']}: {a['current']}{a['unit']} (padrão {a['default']}{a['unit']})"
                for a in wmi_anoms
            )
            checks.append(self._build_check_item(
                "wmi_power_budget",
                "Limites de Energia Lenovo (Firmware WMI)",
                "warn",
                "Alguns limites de energia do firmware Lenovo estão abaixo do valor padrão de fábrica.",
                desc_list,
                fix_id="fix_wmi_defaults",
                fix_label="Restaurar Padrão WMI",
            ))

        # 3) CPU Potência (RAPL & RAPL-MMIO) + Turbo Boost
        if self.features.custom_tdp or self.features.turbo_boost:
            pl1_w, pl2_w = self.get_cpu_tdp_limits() if self.features.custom_tdp else (0, 0)
            mmio_pl1, mmio_pl2 = self._read_rapl_mmio_limits()
            turbo_on = self.get_cpu_turbo() if self.features.turbo_boost else True
            tdp_detail = f"RAPL: {pl1_w}W / {pl2_w}W"
            if mmio_pl1 > 0:
                tdp_detail += f" • RAPL-MMIO: {mmio_pl1}W / {mmio_pl2}W"
            tdp_detail += f" • Turbo Boost: {'Ativado' if turbo_on else 'DESATIVADO'}"

            if ac_online and not eco_on and not turbo_on:
                checks.append(self._build_check_item(
                    "cpu_power_tdp",
                    "Processador (Turbo Boost Desligado)",
                    "error",
                    "O Turbo Boost do processador está desligado mesmo na tomada, deixando o notebook bem mais lento.",
                    tdp_detail,
                    fix_id="fix_cpu_power",
                    fix_label="Reativar Turbo e TDP",
                ))
            elif ac_online and not eco_on and active_prof in ("balanced", "performance", "max-power") and (
                (0 < pl1_w <= 25) or (0 < mmio_pl1 <= 25)
            ):
                checks.append(self._build_check_item(
                    "cpu_power_tdp",
                    "Processador (Potência CPU Limitada)",
                    "warn",
                    (
                        f"O limite sustentado da CPU está baixo ({min(x for x in (pl1_w, mmio_pl1) if x > 0)}W) na tomada. "
                        "Isso pode limitar o desempenho em jogos e tarefas pesadas."
                    ),
                    tdp_detail,
                    fix_id="fix_cpu_power",
                    fix_label="Restaurar Potência CPU",
                ))
            else:
                checks.append(self._build_check_item(
                    "cpu_power_tdp",
                    "Processador (Turbo & Potência TDP)",
                    "ok",
                    "Processador sem travas anormais de potência ou clock.",
                    tdp_detail,
                ))

        # 4) Modo Viagem deixado na tomada + Sincronização com GNOME / KDE (power-profiles-daemon)
        if eco_on and ac_online:
            checks.append(self._build_check_item(
                "eco_on_ac",
                "Modo Viagem Ativo na Tomada",
                "warn",
                "O Modo Viagem está ligado mesmo com o carregador conectado — isso limita CPU, brilho e GPU.",
                "Desative o Modo Viagem para recuperar o desempenho total na tomada.",
                fix_id="fix_eco_on_ac",
                fix_label="Desativar Modo Viagem",
            ))

        gov_locked_ppd = False
        if self._is_intel_pstate_active() and self.features.cpu_governor:
            cur_gov = self.get_cpu_governor()
            if cur_gov == "performance":
                gov_locked_ppd = True

        ppd_prof = self._query_ppd_active_profile()
        expected_ppd = {"low-power": "power-saver", "balanced": "balanced", "performance": "performance"}.get(active_prof)
        if gov_locked_ppd:
            checks.append(self._build_check_item(
                "profile_ppd_sync",
                "Sincronização de Energia (GNOME / KDE)",
                "warn",
                "O governor da CPU está travado em 'performance' no driver intel_pstate, impedindo o sistema (GNOME/KDE) de trocar perfis de energia.",
                f"Perfil kernel: {active_prof} • power-profiles-daemon: {ppd_prof or 'indisponível'}",
                fix_id="fix_profile_sync",
                fix_label="Corrigir Sincronização",
            ))
        elif ppd_prof and expected_ppd and ppd_prof != expected_ppd:
            checks.append(self._build_check_item(
                "profile_ppd_sync",
                "Sincronização de Energia (App ↔ Sistema)",
                "warn",
                f"O perfil do hardware ({active_prof}) está diferente do painel do sistema ({ppd_prof}).",
                "Clique em corrigir para alinhar o Ducksvantage com o GNOME/KDE.",
                fix_id="fix_profile_sync",
                fix_label="Sincronizar Perfis",
            ))
        else:
            checks.append(self._build_check_item(
                "profile_ppd_sync",
                "Sincronização de Energia (App ↔ Sistema)",
                "ok",
                "Perfil de desempenho e painel de energia do sistema estão sincronizados.",
                f"Perfil ativo: {self.get_profile_info(active_prof).get('short_title', active_prof)} • Sistema: {ppd_prof or 'N/A'}",
            ))

        # 5) Temperaturas, Ventoinhas & Thermal Throttling
        cpu_m = self.get_cpu_metrics()
        fan_m = self.get_fan_metrics()
        gpu_temp = nv["temp_c"] if (nv["present"] and not nv["suspended_d3cold"]) else 0.0
        thr_st = self.get_throttling_status()
        thermal_thr_active = bool(thr_st.get("cpu_throttling") or thr_st.get("gpu_thermal_throttling"))
        thr_reasons = ", ".join(thr_st.get("reasons") or [])
        temp_detail = f"CPU: {cpu_m.temperature_c:.0f}°C"
        if gpu_temp > 0:
            temp_detail += f" • GPU: {gpu_temp:.0f}°C"
        if fan_m.available:
            temp_detail += f" • Ventoinha: {fan_m.rpm} RPM"

        if cpu_m.temperature_c >= 93.0 or gpu_temp >= 86.0 or thermal_thr_active:
            checks.append(self._build_check_item(
                "thermal_fan",
                "Temperatura & Refrigeração",
                "error",
                "Temperatura muito alta detectada! O notebook está reduzindo velocidade para se proteger do calor.",
                f"{temp_detail} • {thr_reasons}".strip(" •"),
                fix_id="fix_fan_turbo" if self.features.fan_control else "",
                fix_label="Ativar Turbo Ventoinhas" if self.features.fan_control else "",
            ))
        elif cpu_m.temperature_c >= 85.0 or gpu_temp >= 80.0:
            checks.append(self._build_check_item(
                "thermal_fan",
                "Temperatura & Refrigeração",
                "warn",
                "Temperaturas elevadas. Se estiver jogando, considere ativar o Turbo nas ventoinhas ou elevar a traseira do notebook.",
                temp_detail,
                fix_id="fix_fan_turbo" if self.features.fan_control else "",
                fix_label="Ativar Turbo Ventoinhas" if self.features.fan_control else "",
            ))
        else:
            checks.append(self._build_check_item(
                "thermal_fan",
                "Temperatura & Refrigeração",
                "ok",
                "Temperaturas e ventilação dentro da faixa saudável.",
                temp_detail,
            ))

        # 6) Permissões UDEV (acesso sem senha ao hardware)
        writable_paths = self.get_active_writable_paths()
        perm_ok, missing_paths = PermissionsManager.check_system_permissions(writable_paths)
        udev_up = PermissionsManager.is_udev_rule_up_to_date()
        if not perm_ok or not udev_up:
            missing_names = ", ".join(os.path.basename(os.path.dirname(p)) + "/" + os.path.basename(p) for p in missing_paths[:4])
            checks.append(self._build_check_item(
                "udev_permissions",
                "Permissões de Hardware (UDEV)",
                "warn",
                f"Alguns controles do hardware ({len(missing_paths)} nós) estão sem permissão direta de escrita.",
                f"Exemplos: {missing_names or 'Regras UDEV desatualizadas'}",
                fix_id="fix_udev",
                fix_label="Reparar Permissões",
            ))
        else:
            checks.append(self._build_check_item(
                "udev_permissions",
                "Permissões de Hardware (UDEV)",
                "ok",
                "Todas as permissões de controle de hardware estão configuradas corretamente.",
                f"{len(writable_paths)} controles liberados sem senha root.",
            ))

        # 7) Memória RAM
        vm = psutil.virtual_memory()
        ram_detail = f"RAM usada: {vm.used / (1024**3):.1f} / {vm.total / (1024**3):.1f} GB ({vm.percent:.0f}%)"
        if vm.percent >= 88.0:
            checks.append(self._build_check_item(
                "memory_pressure",
                "Memória RAM",
                "warn",
                "Uso de memória RAM muito alto — pode causar travamentos (engasgos) no sistema ou fechar jogos.",
                ram_detail,
            ))
        else:
            checks.append(self._build_check_item(
                "memory_pressure",
                "Memória RAM",
                "ok",
                "Memória RAM disponível em nível saudável.",
                ram_detail,
            ))

        return self._finalize_diagnostic_report(checks)

    # -------------------------------------------------------------------------
    # 2. Verificação Específica para Jogos (Baixo FPS / Crash)
    # -------------------------------------------------------------------------
    def run_game_health_check(self) -> Dict[str, Any]:
        """
        Diagnostica por que um jogo está com baixo FPS, engasgos ou fechando sozinho (crash):
        carregador, perfil térmico, trava de 20W da GPU, uso da GPU integrada vs NVIDIA,
        CPU TDP/Turbo, temperaturas, RAM/VRAM, driver Vulkan e logs de crash recentes.
        """
        checks: List[Dict[str, str]] = []
        ac_online = (self._get_ac_online() == 1)
        eco_on = bool(self.get_eco_travel_mode())
        active_prof = self.normalize_profile(self.get_platform_profile()) if self.features.platform_profile else "balanced"

        active_game = self.get_active_game()
        if not active_game and hasattr(self, "detect_running_game_process"):
            try:
                active_game = self.detect_running_game_process()
            except Exception:
                active_game = None

        # 1) Carregador AC
        if not ac_online:
            checks.append(self._build_check_item(
                "game_power_ac",
                "Carregador Conectado",
                "error",
                "O notebook está na bateria! Jogos na bateria perdem até 70% de FPS porque a GPU e CPU reduzem a potência automaticamente.",
                "Conecte o carregador original Lenovo para obter desempenho máximo.",
            ))
        else:
            checks.append(self._build_check_item(
                "game_power_ac",
                "Carregador Conectado",
                "ok",
                "Carregador conectado — energia completa liberada para jogos.",
                "Fonte AC ativa.",
            ))

        # 2) Perfil Térmico & Modo Viagem
        if eco_on:
            checks.append(self._build_check_item(
                "game_profile_eco",
                "Perfil de Energia para Jogos",
                "error",
                "O Modo Viagem está ligado! Ele limita a CPU a 15W, desliga o Turbo e suspende a GPU.",
                "Desative o Modo Viagem e mude para Modo Desempenho.",
                fix_id="fix_game_profile",
                fix_label="Ativar Modo Desempenho",
            ))
        elif active_prof in ("low-power", "quiet"):
            checks.append(self._build_check_item(
                "game_profile_eco",
                "Perfil de Energia para Jogos",
                "warn",
                "O notebook está no Modo Silencioso, o que limita bastante o desempenho em jogos.",
                f"Perfil atual: {self.get_profile_info(active_prof).get('short_title', active_prof)}",
                fix_id="fix_game_profile",
                fix_label="Mudar para Desempenho",
            ))
        else:
            checks.append(self._build_check_item(
                "game_profile_eco",
                "Perfil de Energia para Jogos",
                "ok",
                f"Perfil adequado para jogos ({self.get_profile_info(active_prof).get('short_title', active_prof)}).",
                f"Perfil kernel: {active_prof}",
            ))

        # 3) GPU NVIDIA Potência (Anti-Trava 20W) & Uso da Placa Dedicada vs Integrada
        nv = self._query_nvidia_power_diagnostics()
        if nv["present"]:
            if not nv["suspended_d3cold"]:
                cur_lim = nv["current_limit_w"]
                def_lim = nv["default_limit_w"]
                max_lim = nv["max_limit_w"]
                powerd = nv["powerd_state"]
                detail_nv = (
                    f"{nv['name']} • Limite: {cur_lim:.0f}W (Padrão {def_lim:.0f}W / Máx {max_lim:.0f}W) • "
                    f"Uso: {nv['util_pct']}% • Clock: {nv['clock_mhz']} MHz • {nv['pstate']}"
                )
                if ac_online and cur_lim > 0 and (cur_lim <= 30.0 or (def_lim >= 35.0 and cur_lim < (def_lim - 8.0))):
                    checks.append(self._build_check_item(
                        "game_gpu_power_20w",
                        "Potência da GPU NVIDIA (TRAVA 20W!)",
                        "error",
                        f"A GPU está travada em {cur_lim:.0f}W! Essa é a causa nº 1 de FPS muito baixo em notebooks gamer no Linux.",
                        detail_nv,
                        fix_id="fix_gpu_power_20w",
                        fix_label="Destravar GPU Agora",
                    ))
                elif powerd in ("inactive", "failed"):
                    checks.append(self._build_check_item(
                        "game_gpu_power_20w",
                        "Dynamic Boost NVIDIA (nvidia-powerd)",
                        "warn",
                        "Serviço nvidia-powerd inativo — a GPU pode não atingir a potência máxima durante jogos.",
                        detail_nv,
                        fix_id="fix_gpu_power_20w",
                        fix_label="Reiniciar nvidia-powerd",
                    ))
                else:
                    checks.append(self._build_check_item(
                        "game_gpu_power_20w",
                        "Potência da GPU NVIDIA",
                        "ok",
                        "Sem trava de 20W detectada na GPU NVIDIA.",
                        detail_nv,
                    ))

            # Verificar se o jogo aberto está usando a placa NVIDIA ou caiu na iGPU Intel/AMD
            if active_game:
                wl = self.get_nvidia_wakelock_processes(force=True)
                nv_procs = wl.get("processes", []) if isinstance(wl, dict) else []
                game_low = active_game.lower()
                on_nvidia = (not nv["suspended_d3cold"]) and (
                    nv["util_pct"] >= 10
                    or nv["vram_used_mb"] >= 350
                    or any(game_low in str(p.get("name", "")).lower() for p in nv_procs)
                )
                if not on_nvidia:
                    nv_state_str = (
                        "Em repouso (D3cold)"
                        if nv["suspended_d3cold"]
                        else f"Uso {nv['util_pct']}% / VRAM {nv['vram_used_mb']} MB"
                    )
                    checks.append(self._build_check_item(
                        "game_gpu_offload",
                        f"Placa Usada pelo Jogo ({active_game})",
                        "error",
                        "O jogo aberto parece estar rodando na placa de vídeo integrada (Intel/AMD) em vez da NVIDIA! Copie o comando Steam abaixo nas Opções de Inicialização do jogo.",
                        f"GPU NVIDIA: {nv_state_str}",
                        fix_id="wake_gpu" if nv["suspended_d3cold"] else "",
                        fix_label="Acordar GPU NVIDIA" if nv["suspended_d3cold"] else "",
                    ))
                else:
                    checks.append(self._build_check_item(
                        "game_gpu_offload",
                        f"Placa Usada pelo Jogo ({active_game})",
                        "ok",
                        "O jogo está usando a placa dedicada NVIDIA corretamente.",
                        f"Uso GPU: {nv['util_pct']}% • VRAM: {nv['vram_used_mb']} / {nv['vram_total_mb']} MB",
                    ))
            else:
                checks.append(self._build_check_item(
                    "game_gpu_offload",
                    "Jogo em Execução (Optimus NVIDIA)",
                    "ok",
                    "Nenhum jogo aberto neste momento. Se algum jogo abrir com FPS muito baixo, cole o comando NVIDIA nas Opções de Inicialização da Steam.",
                    "Você também pode rodar esta verificação com o jogo aberto em segundo plano.",
                ))

        # 4) CPU Turbo & RAPL / RAPL-MMIO
        if self.features.custom_tdp or self.features.turbo_boost:
            pl1_w, pl2_w = self.get_cpu_tdp_limits() if self.features.custom_tdp else (0, 0)
            mmio_pl1, mmio_pl2 = self._read_rapl_mmio_limits()
            turbo_on = self.get_cpu_turbo() if self.features.turbo_boost else True
            if (not turbo_on) or (ac_online and ((0 < pl1_w <= 25) or (0 < mmio_pl1 <= 25))):
                checks.append(self._build_check_item(
                    "game_cpu_tdp_turbo",
                    "CPU em Jogos (Turbo / Limite de Watts)",
                    "error" if not turbo_on else "warn",
                    "A CPU está com Turbo Boost desligado ou limite de potência baixo, causando quedas de FPS (gargalo de CPU).",
                    f"Turbo: {'ON' if turbo_on else 'OFF'} • RAPL: {pl1_w}/{pl2_w}W • MMIO: {mmio_pl1}/{mmio_pl2}W",
                    fix_id="fix_cpu_power",
                    fix_label="Liberar Potência CPU",
                ))
            else:
                checks.append(self._build_check_item(
                    "game_cpu_tdp_turbo",
                    "CPU em Jogos (Turbo / Limite de Watts)",
                    "ok",
                    "Processador liberado com Turbo Boost ativo.",
                    f"RAPL: {pl1_w}/{pl2_w}W" + (f" • MMIO: {mmio_pl1}/{mmio_pl2}W" if mmio_pl1 > 0 else ""),
                ))

        # 5) Temperaturas & Throttling
        cpu_m = self.get_cpu_metrics()
        gpu_temp = nv["temp_c"] if (nv["present"] and not nv["suspended_d3cold"]) else 0.0
        thr_st = self.get_throttling_status()
        thermal_thr_active = bool(thr_st.get("cpu_throttling") or thr_st.get("gpu_thermal_throttling"))
        if cpu_m.temperature_c >= 92.0 or gpu_temp >= 85.0 or thermal_thr_active:
            checks.append(self._build_check_item(
                "game_thermals",
                "Superaquecimento (Queda de FPS por Calor)",
                "error",
                "O notebook está muito quente e reduzindo os clocks para esfriar (Thermal Throttling).",
                f"CPU: {cpu_m.temperature_c:.0f}°C • GPU: {gpu_temp:.0f}°C",
                fix_id="fix_fan_turbo" if self.features.fan_control else "",
                fix_label="Ligar Turbo Ventoinhas" if self.features.fan_control else "",
            ))
        else:
            checks.append(self._build_check_item(
                "game_thermals",
                "Temperatura em Jogos",
                "ok",
                "Sem sinal de superaquecimento no momento.",
                f"CPU: {cpu_m.temperature_c:.0f}°C" + (f" • GPU: {gpu_temp:.0f}°C" if gpu_temp > 0 else ""),
            ))

        # 6) VRAM & RAM (Crashes e Engasgos / Stuttering)
        vm = psutil.virtual_memory()
        vram_pct = (
            (nv["vram_used_mb"] / float(nv["vram_total_mb"])) * 100.0
            if (nv["present"] and not nv["suspended_d3cold"] and nv["vram_total_mb"] > 0)
            else 0.0
        )
        if vram_pct >= 90.0 or vm.percent >= 88.0:
            checks.append(self._build_check_item(
                "game_vram_ram",
                "Memória RAM / VRAM (Risco de Crash ou Stutter)",
                "warn",
                "A memória RAM ou de vídeo (VRAM) está quase cheia! Isso costuma causar travadinhas ou fechar o jogo sozinho.",
                f"RAM: {vm.percent:.0f}% ({vm.used/(1024**3):.1f}/{vm.total/(1024**3):.1f} GB) • VRAM: {vram_pct:.0f}% ({nv['vram_used_mb']}/{nv['vram_total_mb']} MB)",
            ))
        else:
            checks.append(self._build_check_item(
                "game_vram_ram",
                "Memória RAM & VRAM",
                "ok",
                "Memória RAM e memória de vídeo com folga.",
                f"RAM: {vm.percent:.0f}%" + (f" • VRAM: {nv['vram_used_mb']}/{nv['vram_total_mb']} MB" if nv["vram_total_mb"] > 0 else ""),
            ))

        # 7) Drivers Vulkan (DXVK / Proton / Steam)
        if nv["present"]:
            nv_icds = glob.glob("/usr/share/vulkan/icd.d/*nvidia*.json") + glob.glob("/etc/vulkan/icd.d/*nvidia*.json")
            if not nv_icds:
                checks.append(self._build_check_item(
                    "game_graphics_stack",
                    "Driver Vulkan NVIDIA (Steam / Proton)",
                    "error",
                    "Arquivo Vulkan ICD da NVIDIA não foi encontrado! Jogos via Proton/DXVK podem falhar ao abrir ou rodar na GPU integrada.",
                    "Instale o pacote nvidia-utils / vulkan-icd-loader da sua distribuição.",
                ))
            else:
                has_gm = bool(shutil.which("gamemoderun"))
                checks.append(self._build_check_item(
                    "game_graphics_stack",
                    "Vulkan NVIDIA & GameMode",
                    "ok",
                    "Driver Vulkan NVIDIA instalado corretamente para jogos Steam/Proton.",
                    f"ICD: {os.path.basename(nv_icds[0])} • GameMode: {'Instalado' if has_gm else 'Opcional (não instalado)'}",
                ))

        # 8) Logs de Crash Recentes (últimos 20 minutos)
        crashes = self._scan_recent_crash_logs()
        if crashes:
            for idx, cr in enumerate(crashes):
                checks.append(self._build_check_item(
                    f"game_crash_{cr['tag']}_{idx}",
                    cr["title"],
                    cr["severity"],
                    cr["desc"],
                    "Detectado nos registros do sistema (últimos 20 min).",
                    fix_id=cr.get("fix_id", ""),
                    fix_label="Destravar GPU / PowerD" if cr.get("fix_id") == "fix_gpu_power_20w" else "",
                ))
        else:
            checks.append(self._build_check_item(
                "game_crash_logs",
                "Registro de Falhas Recentes (Crashes)",
                "ok",
                "Nenhum erro crítico de memória (OOM), driver NVIDIA (Xid) ou crash foi encontrado nos últimos 20 minutos.",
                "Sistema estável no log recente.",
            ))

        report = self._finalize_diagnostic_report(checks)
        report["detected_game"] = active_game
        report["steam_launch_cmd"] = STEAM_NVIDIA_LAUNCH_CMD
        return report

    @staticmethod
    def _finalize_diagnostic_report(checks: List[Dict[str, str]]) -> Dict[str, Any]:
        errors = [c for c in checks if c["status"] == "error"]
        warns = [c for c in checks if c["status"] == "warn"]
        fixable_ids: List[str] = []
        for c in checks:
            fid = c.get("fix_id", "")
            if fid and fid not in fixable_ids:
                fixable_ids.append(fid)

        if errors:
            overall = "error"
            summary = f"{len(errors)} problema(s) crítico(s) encontrado(s) — clique em 'Corrigir Tudo' para resolver."
        elif warns:
            overall = "warn"
            summary = f"{len(warns)} ponto(s) de atenção encontrado(s)."
        else:
            overall = "ok"
            summary = "Tudo certo! Nenhum problema de desempenho ou energia foi encontrado."

        return {
            "overall": overall,
            "summary": summary,
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            "checks": checks,
            "fixable_ids": fixable_ids,
        }

    # -------------------------------------------------------------------------
    # 3. Reparos Automáticos em 1 Clique
    # -------------------------------------------------------------------------
    def fix_diagnostic_issue(self, fix_id: str, allow_elevation: bool = True) -> Tuple[bool, str]:
        """Executa o reparo seguro correspondente a um item do diagnóstico."""
        fid = str(fix_id or "").strip().lower()

        if fid == "wake_gpu":
            return self.wake_nvidia_gpu(keep_awake=False, restore_control="auto", allow_elevation=allow_elevation)

        if fid == "fix_eco_on_ac":
            return self.set_eco_travel_mode(False, allow_elevation=allow_elevation)

        if fid == "fix_fan_turbo":
            return self.apply_cooling_preset("max", allow_elevation=allow_elevation)

        if fid == "fix_udev":
            return PermissionsManager.install_udev_rules(self.get_active_writable_paths())

        if fid == "fix_game_profile":
            msgs: List[str] = []
            if self.get_eco_travel_mode():
                ok_e, msg_e = self.set_eco_travel_mode(False, allow_elevation=allow_elevation)
                msgs.append("Modo Viagem desativado" if ok_e else msg_e)
            if self.features.platform_profile:
                ok_p, msg_p = self.set_platform_profile("performance", allow_elevation=allow_elevation)
                if not ok_p:
                    return False, msg_p
                msgs.append("Perfil ajustado para Desempenho")
            return True, " • ".join(msgs) if msgs else "Perfil pronto para jogos."

        if fid == "fix_profile_sync":
            if self._is_intel_pstate_active() and self.features.cpu_governor:
                self.set_cpu_governor("powersave", allow_elevation=allow_elevation)
            cur_p = self.normalize_profile(self.get_platform_profile()) if self.features.platform_profile else "balanced"
            self._sync_cpu_epp_for_profile(cur_p)
            if cur_p in ("low-power", "balanced", "performance"):
                self._sync_power_profiles_daemon(cur_p)
            return True, f"Sincronização de energia restaurada (perfil {cur_p} alinhado com o sistema)."

        if fid == "fix_wmi_defaults":
            return self._restore_wmi_power_defaults(allow_elevation=allow_elevation)

        if fid == "fix_cpu_power":
            steps: List[str] = []
            if self.features.turbo_boost:
                ok_t, _ = self.set_cpu_turbo(True, allow_elevation=allow_elevation)
                if ok_t:
                    steps.append("Turbo Boost reativado")
            if self._is_intel_pstate_active() and self.features.cpu_governor:
                cur_g = self.get_cpu_governor()
                if cur_g == "performance":
                    self.set_cpu_governor("powersave", allow_elevation=allow_elevation)
            if self.features.custom_tdp:
                boot = getattr(self, "_boot_rapl_limits_uw", None)
                if boot and len(boot) == 2 and boot[0] >= 30_000_000:
                    tgt_pl1 = max(35, min(95, int(boot[0] // 1_000_000)))
                    tgt_pl2 = max(tgt_pl1, min(115, int(boot[1] // 1_000_000)))
                else:
                    tgt_pl1, tgt_pl2 = 45, 70
                ok_tdp, _ = self.set_cpu_tdp_limits(tgt_pl1, tgt_pl2, allow_elevation=allow_elevation)
                if ok_tdp:
                    steps.append(f"TDP/MMIO restaurado para {tgt_pl1}W / {tgt_pl2}W")
            cur_p = self.normalize_profile(self.get_platform_profile()) if self.features.platform_profile else "balanced"
            self._sync_cpu_epp_for_profile(cur_p)
            return (True, " • ".join(steps) if steps else "Potência da CPU verificada.")

        if fid == "fix_gpu_power_20w":
            return self._fix_gpu_power_20w_lock(allow_elevation=allow_elevation)

        return False, f"Correção '{fix_id}' não reconhecida."

    def _restore_wmi_power_defaults(self, allow_elevation: bool = True) -> Tuple[bool, str]:
        """Restaura atributos Lenovo WMI Other (cTGP, PPAB, AC Offset, cpu/gpu_temp) ao padrão de fábrica."""
        wmi_dir = self.paths.lenovo_wmi_attr_dir
        if not wmi_dir or not os.path.isdir(wmi_dir):
            return False, "Atributos Lenovo WMI Other não encontrados."

        prev_prof = self.normalize_profile(self.get_platform_profile()) if self.features.platform_profile else "balanced"
        pairs: List[Tuple[str, str]] = []
        for attr_id in ("gpu_nv_ctgp", "gpu_nv_ppab", "gpu_nv_ac_offset", "cpu_temp", "gpu_temp"):
            cur_p = os.path.join(wmi_dir, attr_id, "current_value")
            def_p = os.path.join(wmi_dir, attr_id, "default_value")
            if os.path.exists(cur_p) and os.path.exists(def_p):
                def_v = self._read_file_text(def_p)
                if def_v:
                    pairs.append((cur_p, def_v))
        if not pairs:
            return True, "Nenhum atributo WMI precisou ser restaurado."

        self._ensure_custom_profile_for_wmi(pairs[0][0], allow_elevation=allow_elevation)
        ok, msg = PermissionsManager.write_multiple_sysfs_values(pairs, allow_elevation=allow_elevation)
        if prev_prof != "custom" and self.features.platform_profile:
            self.set_platform_profile(prev_prof, allow_elevation=False)
        return ok, ("Limites de energia Lenovo WMI restaurados para o padrão de fábrica." if ok else msg)

    def _fix_gpu_power_20w_lock(self, allow_elevation: bool = True) -> Tuple[bool, str]:
        """
        Corrige a trava de 20W na GPU NVIDIA (comum em Lenovo LOQ / Legion Linux):
          1. Acorda a GPU se estiver em D3cold.
          2. Restaura atributos Lenovo WMI de potência da GPU (cTGP / PPAB / AC Offset).
          3. Faz um ciclo rápido no platform_profile (balanced -> perfil alvo) para destravar o SBIOS/EC.
          4. Reinicia nvidia-powerd e redefine clocks/power limit via nvidia-smi (em um único pkexec).
        """
        actions: List[str] = []

        # 1. Acordar GPU PCIe se necessário
        if self.paths.nvidia_pci_power_control and os.path.exists(self.paths.nvidia_pci_power_control):
            self.wake_nvidia_gpu(keep_awake=False, restore_control="auto", allow_elevation=False)

        # 2. Restaurar WMI se estiver rebaixado
        if self._read_wmi_power_anomalies():
            ok_w, _ = self._restore_wmi_power_defaults(allow_elevation=allow_elevation)
            if ok_w:
                actions.append("WMI GPU restaurado")

        # 3. Resetar SBIOS/EC ciclando platform_profile (balanced -> performance)
        if self.features.platform_profile and self.paths.platform_profile:
            cur_p = self.normalize_profile(self.get_platform_profile())
            target_p = "performance" if cur_p in ("low-power", "quiet") else cur_p
            if target_p == "custom":
                target_p = "performance"
            tmp_p = "balanced" if target_p != "balanced" else "performance"
            ok_1, _ = self.set_platform_profile(tmp_p, allow_elevation=False, preserve_fan_override=True)
            if ok_1:
                time.sleep(0.25)
                self.set_platform_profile(target_p, allow_elevation=False, preserve_fan_override=True)
                actions.append("SBIOS/EC re-sincronizado")

        # 4. Reiniciar nvidia-powerd + resetar clocks e power limit via nvidia-smi em um único comando privilegiado
        nv_before = self._query_nvidia_power_diagnostics()
        target_pl = int(round(nv_before["max_limit_w"] or nv_before["default_limit_w"] or 0))
        root_cmds: List[str] = []
        if nv_before["powerd_state"] != "not-found" and shutil.which("systemctl"):
            root_cmds.append("systemctl restart nvidia-powerd.service 2>/dev/null || true")
        if shutil.which("nvidia-smi"):
            root_cmds.append("nvidia-smi -rgc 2>/dev/null || true")
            if target_pl >= 35:
                root_cmds.append(f"nvidia-smi -pl {target_pl} 2>/dev/null || true")

        if root_cmds and allow_elevation:
            full_cmd = " ; ".join(root_cmds)
            if os.geteuid() == 0:
                subprocess.run(["sh", "-c", full_cmd], capture_output=True, text=True, timeout=15)
                actions.append("nvidia-powerd & limite de energia redefinidos")
            elif shutil.which("pkexec"):
                try:
                    res = subprocess.run(["pkexec", "sh", "-c", full_cmd], capture_output=True, text=True, timeout=30)
                    if res.returncode == 0:
                        actions.append("nvidia-powerd & limite de energia redefinidos")
                    else:
                        actions.append("elevação cancelada (somente reset EC/WMI aplicado)")
                except Exception:
                    pass

        # Limpa caches e re-lê potência
        self._cached_nvidia_metrics = None
        self._last_nvidia_smi_time = 0.0
        nv_after = self._query_nvidia_power_diagnostics()
        lim_txt = f" Limite atual: {nv_after['current_limit_w']:.0f}W." if nv_after["current_limit_w"] > 0 else ""
        if actions:
            return True, "Correção de potência da GPU concluída (" + ", ".join(actions) + ")." + lim_txt
        return True, "Verificação/redefinição da GPU concluída." + lim_txt

    def fix_all_diagnostic_issues(
        self, fix_ids: List[str], allow_elevation: bool = True
    ) -> Tuple[bool, str]:
        """Executa todas as correções automáticas recomendadas em sequência segura."""
        if not fix_ids:
            return True, "Nenhuma correção automática pendente."
        # Ordem segura: sair do Eco -> permissões -> CPU -> WMI -> GPU 20W -> Sync -> Fan
        priority = {
            "fix_eco_on_ac": 1,
            "fix_game_profile": 2,
            "fix_udev": 3,
            "fix_cpu_power": 4,
            "fix_wmi_defaults": 5,
            "fix_gpu_power_20w": 6,
            "fix_profile_sync": 7,
            "wake_gpu": 8,
            "fix_fan_turbo": 9,
        }
        ordered = sorted(dict.fromkeys(fix_ids), key=lambda k: priority.get(k, 50))
        ok_msgs: List[str] = []
        err_msgs: List[str] = []
        for fid in ordered:
            ok, msg = self.fix_diagnostic_issue(fid, allow_elevation=allow_elevation)
            if ok:
                ok_msgs.append(msg)
            else:
                err_msgs.append(msg)
        if err_msgs and not ok_msgs:
            return False, " | ".join(err_msgs)
        if err_msgs:
            return True, f"Aplicado com avisos: {' • '.join(ok_msgs)} (Avisos: {'; '.join(err_msgs)})"
        return True, " • ".join(ok_msgs)
