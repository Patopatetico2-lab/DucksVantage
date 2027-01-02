"""
Gerenciamento de Permissões e Regras UDEV para o Ducksvantage (core/permissions.py).
Permite que o usuário aplique configurações de hardware (/sys/) em qualquer notebook Lenovo
sem precisar de senha root contínua (incluindo Custom TDP PL1/PL2, Eco-Mode D3cold e Copilot Key).
"""

import os
import glob
import shlex
import shutil
import subprocess
from typing import Dict, List, Tuple

UDEV_RULE_PATH = "/etc/udev/rules.d/99-ducksvantage.rules"
LEGACY_UDEV_RULE_PATH = "/etc/udev/rules.d/99-lenovo-loq-control.rules"
MODPROBE_CONF_PATH = "/etc/modprobe.d/99-ducksvantage.conf"
MODPROBE_CONF_CONTENT = (
    "# Ducksvantage - Telemetria RPM e controles de ventoinha Lenovo WMI\n"
    "options lenovo_wmi_other expose_all_fans=1 relax_fan_constraint=1\n"
)

UDEV_RULE_CONTENT = """# ====================================================================
# Ducksvantage - Regras UDEV Universais Lenovo (Legion, LOQ, IdeaPad, Yoga)
# Permite escrita nos nós de ACPI, CPU, TDP, GPU D3cold, Teclado e Bateria
# ====================================================================

# 1. Perfil de Plataforma ACPI (Quiet, Balanced, Performance, Max-Power)
ACTION=="add|change", SUBSYSTEM=="acpi", RUN+="/bin/sh -c 'chmod 0666 /sys/firmware/acpi/platform_profile 2>/dev/null || true'"
ACTION=="add|change", SUBSYSTEM=="platform", RUN+="/bin/sh -c 'chmod 0666 /sys/firmware/acpi/platform_profile 2>/dev/null || true'"
ACTION=="add|change", SUBSYSTEM=="platform-profile", RUN+="/bin/sh -c 'chmod 0666 /sys/firmware/acpi/platform_profile /sys/class/platform-profile/*/profile 2>/dev/null || true'"

# 2. Driver Universal Lenovo Ideapad ACPI (VPC*)
ACTION=="add|change", SUBSYSTEM=="platform", KERNEL=="VPC*", RUN+="/bin/sh -c 'chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/conservation_mode /sys/bus/platform/drivers/ideapad_acpi/VPC*/rapid_charge /sys/bus/platform/drivers/ideapad_acpi/VPC*/fn_lock /sys/bus/platform/drivers/ideapad_acpi/VPC*/usb_charging /sys/bus/platform/drivers/ideapad_acpi/VPC*/camera_power /sys/bus/platform/drivers/ideapad_acpi/VPC*/touchpad /sys/bus/platform/drivers/ideapad_acpi/VPC*/fan_mode /sys/bus/platform/drivers/ideapad_acpi/VPC*/lcd_overdrive /sys/bus/platform/drivers/ideapad_acpi/VPC*/gpu_mode 2>/dev/null || true'"

# 2b. Módulo mínimo ducksvantage_fan / LenovoLegionLinux (legion / legion_laptop) — Velocidade Máxima Real (fan_fullspeed)
ACTION=="add|change", SUBSYSTEM=="platform", RUN+="/bin/sh -c 'chmod 0666 /sys/bus/platform/drivers/ducksvantage_fan/*/fan_fullspeed /sys/devices/platform/ducksvantage_fan/fan_fullspeed /sys/bus/platform/drivers/legion/*/fan_fullspeed /sys/bus/platform/drivers/legion/*/full_fan_speed /sys/bus/platform/drivers/legion_laptop/*/fan_fullspeed /sys/bus/platform/drivers/legion_laptop/*/full_fan_speed 2>/dev/null || true'"

# 3. Modos de Carregamento da Bateria (Rapid Charge / Long Life / ThinkPad Thresholds)
ACTION=="add|change", SUBSYSTEM=="power_supply", RUN+="/bin/sh -c 'chmod 0666 /sys/class/power_supply/BAT*/charge_types /sys/class/power_supply/BAT*/charge_control_start_threshold /sys/class/power_supply/BAT*/charge_control_end_threshold 2>/dev/null || true'"

# 4. Retroiluminação do Teclado (Kbd Backlight)
ACTION=="add|change", SUBSYSTEM=="leds", RUN+="/bin/sh -c 'chmod 0666 /sys/class/leds/*kbd_backlight*/brightness 2>/dev/null || true'"

# 5. Controle de CPU Turbo Boost (Intel P-State / AMD CPUFreq), Scaling Governor e EPP
ACTION=="add|change", SUBSYSTEM=="cpu", RUN+="/bin/sh -c 'chmod 0666 /sys/devices/system/cpu/intel_pstate/no_turbo /sys/devices/system/cpu/cpufreq/boost /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor /sys/devices/system/cpu/cpu*/cpufreq/energy_performance_preference 2>/dev/null || true'"

# 6. Limites de TDP Customizados (Intel RAPL & RAPL-MMIO PL1 / PL2) e Suspensão D3cold PCI
ACTION=="add|change", SUBSYSTEM=="powercap", RUN+="/bin/sh -c 'chmod 0666 /sys/class/powercap/intel-rapl*/constraint_*_power_limit_uw /sys/class/powercap/intel-rapl-mmio*/constraint_*_power_limit_uw 2>/dev/null || true'"
ACTION=="add|change", SUBSYSTEM=="pci", RUN+="/bin/sh -c 'chmod 0666 /sys/bus/pci/devices/*/power/control 2>/dev/null || true'"

# 7. Leitura de Eventos de Teclas Especiais (Tecla Copilot F8/F23, Ideapad extra buttons & Teclados) — restrito à sessão ativa (uaccess)
SUBSYSTEM=="input", KERNEL=="event*", ENV{ID_INPUT_KEYBOARD}=="1", MODE="0660", GROUP="input", TAG+="uaccess"
SUBSYSTEM=="input", KERNEL=="event*", ATTRS{name}=="Ideapad extra buttons", MODE="0660", GROUP="input", TAG+="uaccess"

# 8. Atributos Térmicos e de Potência Lenovo WMI Other (CPU/GPU Temp Limits, AC Offset, PPT, Overdrive) e Hwmon PWM
ACTION=="add|change", SUBSYSTEM=="firmware-attributes", RUN+="/bin/sh -c 'chmod 0666 /sys/class/firmware-attributes/*/attributes/*/current_value 2>/dev/null || true'"
ACTION=="add|change", SUBSYSTEM=="wmi", RUN+="/bin/sh -c 'chmod 0666 /sys/class/firmware-attributes/*/attributes/*/current_value 2>/dev/null || true'"
ACTION=="add|change", SUBSYSTEM=="hwmon", RUN+="/bin/sh -c 'chmod 0666 /sys/class/hwmon/hwmon*/pwm* /sys/class/hwmon/hwmon*/fan*_target 2>/dev/null || true'"

# 9. Controle de Economia de Energia de Rede (Wi-Fi / Ethernet PCIe Runtime PM)
ACTION=="add|change", SUBSYSTEM=="net", RUN+="/bin/sh -c 'chmod 0666 /sys/class/net/*/device/power/control 2>/dev/null || true'"

# 10. Teclado RGB 4-Zonas Lenovo Legion/LOQ (Controlador USB ITE 048d) — acesso restrito ao usuário da sessão ativa
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="048d", MODE="0660", TAG+="uaccess"

# 11. Controle de Wake-on-USB (evita receptor/mouse 2.4GHz acordar notebook na mochila)
ACTION=="add|change", SUBSYSTEM=="usb", RUN+="/bin/sh -c 'chmod 0666 /sys/bus/usb/devices/*/power/wakeup 2>/dev/null || true'"

# 12. Brilho Automático da Tela (Backlight sysfs)
ACTION=="add|change", SUBSYSTEM=="backlight", RUN+="/bin/sh -c 'chmod 0666 /sys/class/backlight/*/brightness 2>/dev/null || true'"
"""


class PermissionsManager:
    """Gerencia checagem de permissões e instalação de regras udev do Ducksvantage."""

    _write_epoch: int = 0
    _last_written: Dict[str, Tuple[int, str]] = {}

    @classmethod
    def _record_write(cls, path: str, value: str) -> None:
        if not path:
            return
        cls._write_epoch += 1
        cls._last_written[path] = (cls._write_epoch, str(value).strip())

    @staticmethod
    def check_system_permissions(paths: List[str]) -> Tuple[bool, List[str]]:
        missing = []
        for p in paths:
            if p and os.path.exists(p) and not os.access(p, os.W_OK):
                missing.append(p)
        return (len(missing) == 0, missing)

    @staticmethod
    def is_udev_rule_installed() -> bool:
        return os.path.exists(UDEV_RULE_PATH) or os.path.exists(LEGACY_UDEV_RULE_PATH)

    @staticmethod
    def is_udev_rule_up_to_date() -> bool:
        """Verifica se o arquivo /etc/udev/rules.d/99-ducksvantage.rules contém todas as regras atuais."""
        if not os.path.exists(UDEV_RULE_PATH):
            return False
        try:
            with open(UDEV_RULE_PATH, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            required_markers = (
                "platform-profile",
                "firmware-attributes",
                "energy_performance_preference",
                "net/*/device/power/control",
                "Ideapad extra buttons",
                "power/wakeup",
                "fan*_target",
                'SUBSYSTEM=="wmi"',
                "charge_control_end_threshold",
                'TAG+="uaccess"',
            )
            has_insecure_kbd = ('MODE="0644"' in content) or ("chmod 0644 /dev/input" in content)
            has_udev = all(m in content for m in required_markers) and not has_insecure_kbd
            if os.path.exists("/sys/module/lenovo_wmi_other/parameters/expose_all_fans"):
                return has_udev and os.path.exists(MODPROBE_CONF_PATH)
            return has_udev
        except OSError:
            return False

    @staticmethod
    def get_udev_rule_content() -> str:
        return UDEV_RULE_CONTENT

    @staticmethod
    def install_udev_rules(custom_paths: List[str] = None) -> Tuple[bool, str]:
        cmd_parts = [
            "mkdir -p /etc/udev/rules.d /etc/modprobe.d",
            f"cat > '{UDEV_RULE_PATH}'",
            f"chmod 644 '{UDEV_RULE_PATH}'",
            (
                f"if [ -e /sys/module/lenovo_wmi_other/parameters/expose_all_fans ] || modinfo -p lenovo_wmi_other 2>/dev/null | grep -q expose_all_fans; then "
                f"printf '%s\\n' '# Ducksvantage - Telemetria RPM e controles de ventoinha Lenovo WMI' 'options lenovo_wmi_other expose_all_fans=1 relax_fan_constraint=1' > '{MODPROBE_CONF_PATH}' && "
                f"chmod 644 '{MODPROBE_CONF_PATH}' && "
                f"(grep -q 'N' /sys/module/lenovo_wmi_other/parameters/expose_all_fans 2>/dev/null && modprobe -r lenovo_wmi_other 2>/dev/null && modprobe lenovo_wmi_other expose_all_fans=1 relax_fan_constraint=1 2>/dev/null) || true; "
                f"else rm -f '{MODPROBE_CONF_PATH}' 2>/dev/null || true; fi"
            ),
            "udevadm control --reload-rules",
            "udevadm trigger",
            "chmod 0666 /sys/firmware/acpi/platform_profile 2>/dev/null || true",
            "chmod 0666 /sys/class/platform-profile/*/profile 2>/dev/null || true",
            "chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/conservation_mode 2>/dev/null || true",
            "chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/rapid_charge 2>/dev/null || true",
            "chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/fn_lock 2>/dev/null || true",
            "chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/usb_charging 2>/dev/null || true",
            "chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/camera_power 2>/dev/null || true",
            "chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/touchpad 2>/dev/null || true",
            "chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/fan_mode 2>/dev/null || true",
            "chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/lcd_overdrive 2>/dev/null || true",
            "chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/gpu_mode 2>/dev/null || true",
            "chmod 0666 /sys/bus/platform/drivers/ducksvantage_fan/*/fan_fullspeed /sys/devices/platform/ducksvantage_fan/fan_fullspeed /sys/bus/platform/drivers/legion/*/fan_fullspeed /sys/bus/platform/drivers/legion/*/full_fan_speed /sys/bus/platform/drivers/legion_laptop/*/fan_fullspeed /sys/bus/platform/drivers/legion_laptop/*/full_fan_speed 2>/dev/null || true",
            "chmod 0666 /sys/class/power_supply/BAT*/charge_types /sys/class/power_supply/BAT*/charge_control_start_threshold /sys/class/power_supply/BAT*/charge_control_end_threshold 2>/dev/null || true",
            "chmod 0666 /sys/class/leds/*kbd_backlight*/brightness 2>/dev/null || true",
            "chmod 0666 /sys/devices/system/cpu/intel_pstate/no_turbo 2>/dev/null || true",
            "chmod 0666 /sys/devices/system/cpu/cpufreq/boost 2>/dev/null || true",
            "chmod 0666 /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor 2>/dev/null || true",
            "chmod 0666 /sys/devices/system/cpu/cpu*/cpufreq/energy_performance_preference 2>/dev/null || true",
            "chmod 0666 /sys/class/powercap/intel-rapl*/constraint_*_power_limit_uw /sys/class/powercap/intel-rapl-mmio*/constraint_*_power_limit_uw 2>/dev/null || true",
            "chmod 0666 /sys/bus/pci/devices/*/power/control 2>/dev/null || true",
            "chmod 0666 /sys/class/firmware-attributes/*/attributes/*/current_value 2>/dev/null || true",
            "chmod 0666 /sys/class/hwmon/hwmon*/pwm* /sys/class/hwmon/hwmon*/fan*_target 2>/dev/null || true",
            "chmod 0666 /sys/class/net/*/device/power/control 2>/dev/null || true",
            "chmod 0666 /sys/bus/usb/devices/*/power/wakeup 2>/dev/null || true",
            "chmod 0666 /sys/class/backlight/*/brightness 2>/dev/null || true",
        ]

        if custom_paths:
            for p in custom_paths:
                if p and PermissionsManager._is_allowed_sysfs_path(p):
                    cmd_parts.append(f"chmod 0666 {shlex.quote(p)} 2>/dev/null || true")

        full_cmd = " && ".join(cmd_parts)

        runner = None
        if shutil.which("pkexec"):
            runner = ["pkexec", "sh", "-c", full_cmd]
        elif shutil.which("kdesu"):
            runner = ["kdesu", "-c", full_cmd]
        else:
            return False, "Nenhum gerenciador de privilégios gráficos (pkexec ou kdesu) encontrado."

        try:
            res = subprocess.run(runner, input=UDEV_RULE_CONTENT, capture_output=True, text=True, timeout=60)
            if res.returncode == 0:
                return True, "Regras UDEV instaladas e permissões liberadas imediatamente!"
            return False, f"Erro ao aplicar regras (código {res.returncode}): {res.stderr or res.stdout}"
        except Exception as e:
            return False, f"Exceção durante execução do pkexec: {e}"

    @staticmethod
    def _is_allowed_sysfs_path(path: str) -> bool:
        norm = os.path.abspath(str(path or ""))
        return norm.startswith("/sys/") or norm.startswith("/dev/")

    @staticmethod
    def _is_safe_direct_write_path(path: str) -> bool:
        norm = os.path.abspath(str(path or ""))
        if norm.startswith(("/sys/", "/dev/")):
            return True
        # Permite diretórios temporários para suíte de testes mantendo bloqueio em /etc, /usr, etc.
        import tempfile as _tf
        tmp_base = os.path.abspath(_tf.gettempdir()) + os.sep
        return norm.startswith(tmp_base)

    @staticmethod
    def write_sysfs_value(path: str, value: str, allow_elevation: bool = True) -> Tuple[bool, str]:
        if not path or not os.path.exists(path):
            return False, f"Caminho sysfs inexistente: {path}"
        if not PermissionsManager._is_safe_direct_write_path(path):
            return False, f"Caminho não permitido fora de /sys ou /dev: {path}"

        clean_val = str(value).strip()

        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(clean_val)
            PermissionsManager._record_write(path, clean_val)
            return True, "Aplicado com sucesso."
        except PermissionError:
            pass
        except Exception as e:
            return False, f"Erro de escrita em {path}: {e}"

        if not allow_elevation:
            return False, f"Permissão negada em {path} (elevação desativada para operações de plano de fundo)."
        if not PermissionsManager._is_allowed_sysfs_path(path):
            return False, f"Elevação Polkit recusada fora de /sys ou /dev: {path}"

        if shutil.which("pkexec"):
            try:
                q_val = shlex.quote(clean_val)
                q_path = shlex.quote(path)
                cmd = f"printf '%s' {q_val} > {q_path} && chmod 0666 {q_path}"
                res = subprocess.run(["pkexec", "sh", "-c", cmd], capture_output=True, text=True, timeout=60)
                if res.returncode == 0:
                    PermissionsManager._record_write(path, clean_val)
                    return True, "Aplicado via elevação Polkit (permissão liberada para a sessão)."
                return False, f"Elevação cancelada ou recusada: {res.stderr.strip()}"
            except Exception as e:
                return False, f"Falha ao executar pkexec: {e}"

        return False, f"Permissão negada em {path}. Clique em 'Configurar Acesso Sem Senha' em Config. & Sistema → Hardware & Permissões."

    @staticmethod
    def write_multiple_sysfs_values(pairs: List[Tuple[str, str]], allow_elevation: bool = True) -> Tuple[bool, str]:
        """Escreve múltiplos valores sysfs em uma única operação (ex: PL1 + PL2 RAPL)."""
        valid_pairs = [(p, str(v).strip()) for p, v in pairs if p and os.path.exists(p)]
        if not valid_pairs:
            return False, "Nenhum nó sysfs válido encontrado para escrita."
        for path, _ in valid_pairs:
            if not PermissionsManager._is_safe_direct_write_path(path):
                return False, f"Caminho não permitido fora de /sys ou /dev: {path}"

        need_pkexec = False
        for path, val in valid_pairs:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(val)
            except PermissionError:
                need_pkexec = True
                break
            except Exception as e:
                return False, f"Erro de escrita em {path}: {e}"

        if not need_pkexec:
            for path, val in valid_pairs:
                PermissionsManager._record_write(path, val)
            return True, "Limites aplicados diretamente no kernel."

        if not allow_elevation:
            return False, "Permissão negada nos nós de potência (elevação desativada)."
        if not all(PermissionsManager._is_allowed_sysfs_path(p) for p, _ in valid_pairs):
            return False, "Elevação Polkit recusada fora de /sys ou /dev."

        if shutil.which("pkexec"):
            try:
                cmds = [
                    f"printf '%s' {shlex.quote(val)} > {shlex.quote(path)} && chmod 0666 {shlex.quote(path)}"
                    for path, val in valid_pairs
                ]
                res = subprocess.run(["pkexec", "sh", "-c", " && ".join(cmds)], capture_output=True, text=True, timeout=60)
                if res.returncode == 0:
                    for path, val in valid_pairs:
                        PermissionsManager._record_write(path, val)
                    return True, "Limites aplicados via Polkit e liberados para a sessão."
                return False, f"Elevação recusada: {res.stderr.strip()}"
            except Exception as e:
                return False, f"Falha no pkexec: {e}"

        return False, "Sem permissão de escrita nos nós de potência. Configure o acesso em Config. & Sistema → Hardware & Permissões."

    @staticmethod
    def write_cpu_governor_all(governor: str, allow_elevation: bool = True) -> Tuple[bool, str]:
        gov_files = sorted(glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_governor"))
        if not gov_files:
            return False, "Interface cpufreq/scaling_governor não encontrada neste kernel."

        clean_gov = governor.strip()
        try:
            for gf in gov_files:
                with open(gf, "w", encoding="utf-8") as f:
                    f.write(clean_gov)
            for gf in gov_files:
                PermissionsManager._record_write(gf, clean_gov)
            return True, f"Governor '{clean_gov}' aplicado em {len(gov_files)} threads."
        except PermissionError:
            pass
        except Exception as e:
            return False, f"Erro ao alterar governor: {e}"

        if not allow_elevation:
            return False, f"Permissão negada para alterar governor (elevação desativada)."

        if shutil.which("pkexec"):
            try:
                q_gov = shlex.quote(clean_gov)
                cmd = (
                    f"for f in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do "
                    f"printf '%s' {q_gov} > \"$f\"; chmod 0666 \"$f\"; done"
                )
                res = subprocess.run(["pkexec", "sh", "-c", cmd], capture_output=True, text=True, timeout=60)
                if res.returncode == 0:
                    for gf in gov_files:
                        PermissionsManager._record_write(gf, clean_gov)
                    return True, f"Governor '{clean_gov}' aplicado em todos os núcleos."
                return False, f"Elevação cancelada: {res.stderr.strip()}"
            except Exception as e:
                return False, f"Falha no pkexec: {e}"

        return False, "Sem permissão para alterar o CPU Governor. Configure o acesso em Config. & Sistema → Hardware & Permissões."
