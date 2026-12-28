#!/usr/bin/env bash
# =============================================================================
# Instalador Universal Multi-Distribuição do Ducksvantage (install.sh)
# Compatível com:
#   - Arch Linux / CachyOS / Manjaro / EndeavourOS (pacman)
#   - Debian / Ubuntu / Pop!_OS / Linux Mint / Zorin (apt)
#   - Fedora / Nobara / RHEL / CentOS (dnf)
#   - openSUSE Tumbleweed / Leap (zypper)
#
# O que este script faz:
#   1. Verifica e instala as dependências nativas (PyQt6, psutil, pynvml).
#   2. Copia os arquivos do Ducksvantage para /opt/ducksvantage.
#   3. Cria o executável global /usr/bin/ducksvantage.
#   4. Instala o ícone vetorial em /usr/share/icons/hicolor/scalable/apps/ducksvantage.svg
#      e o atalho de menu em /usr/share/applications/ducksvantage.desktop.
#   5. Instala automaticamente as regras UDEV em /etc/udev/rules.d/99-ducksvantage.rules
#      e recarrega o udevadm para que o app opere SEM SENHA ROOT em qualquer distro.
# =============================================================================

set -e

APP_NAME="ducksvantage"
INSTALL_DIR="/opt/ducksvantage"
BIN_PATH="/usr/bin/ducksvantage"
UDEV_RULE_SRC="packaging/99-ducksvantage.rules"
UDEV_RULE_DST="/etc/udev/rules.d/99-ducksvantage.rules"
DESKTOP_SRC="packaging/ducksvantage.desktop"
DESKTOP_DST="/usr/share/applications/ducksvantage.desktop"
ICON_SRC="assets/app_icon.svg"
ICON_DST="/usr/share/icons/hicolor/scalable/apps/ducksvantage.svg"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ "$EUID" -ne 0 ]; then
    echo "====================================================================="
    echo " [!] Elevando privilégios com sudo para instalar regras UDEV e ícone..."
    echo "====================================================================="
    exec sudo bash "$0" "$@"
fi

echo "====================================================================="
echo "   Ducksvantage - Instalador Universal Linux (Legion / LOQ / IdeaPad)"
echo "====================================================================="

# 1. Detectar Gerenciador de Pacotes da Distribuição e Instalar Dependências
install_dependencies() {
    echo "[1/5] Verificando dependências do sistema (Python3, PyQt6, psutil, dbus, pynvml)..."
    if command -v pacman >/dev/null 2>&1; then
        echo "  -> Distribuição baseada em Arch Linux / CachyOS detectada (pacman)."
        pacman -S --needed --noconfirm python python-pyqt6 python-psutil python-dbus python-pynvml || \
        pacman -S --needed --noconfirm python python-pyqt6 python-psutil python-dbus || true
    elif command -v apt-get >/dev/null 2>&1; then
        echo "  -> Distribuição baseada em Debian / Ubuntu / Pop!_OS detectada (apt)."
        apt-get update -qq
        apt-get install -y python3 python3-pyqt6 python3-psutil python3-dbus pkexec || \
        apt-get install -y python3 python3-pyqt6 python3-psutil python3-dbus || true
    elif command -v dnf >/dev/null 2>&1; then
        echo "  -> Distribuição baseada em Fedora / Nobara detectada (dnf)."
        dnf install -y python3 python3-pyqt6 python3-psutil python3-dbus polkit || \
        dnf install -y python3 python3-pyqt6 python3-psutil python3-dbus || true
    elif command -v zypper >/dev/null 2>&1; then
        echo "  -> Distribuição baseada em openSUSE detectada (zypper)."
        zypper --non-interactive install python3 python3-qt6 python3-psutil python3-dbus-python || true
    else
        echo "  -> Gerenciador de pacotes não reconhecido. Verificando módulos via Python..."
    fi
}

if [ "${SKIP_DEPS:-0}" != "1" ]; then
    install_dependencies
fi

# 2. Instalar Arquivos da Aplicação em /opt/ducksvantage
echo "[2/5] Instalando arquivos do Ducksvantage em ${INSTALL_DIR}..."
mkdir -p "${INSTALL_DIR}"
cp -r main.py ui_main.py test_backend.py setup_udev.sh uninstall.sh styles.qss core ui assets packaging plasmoid "${INSTALL_DIR}/"
chmod -R a+rX "${INSTALL_DIR}"
chmod +x "${INSTALL_DIR}/main.py" "${INSTALL_DIR}/setup_udev.sh" "${INSTALL_DIR}/uninstall.sh"

# 3. Criar Executável Global /usr/bin/ducksvantage
echo "[3/5] Criando lançador global em ${BIN_PATH}..."
cat << 'EOF' > "${BIN_PATH}"
#!/usr/bin/env bash
cd /opt/ducksvantage
exec python3 /opt/ducksvantage/main.py "$@"
EOF
chmod 0755 "${BIN_PATH}"

# 4. Instalar Ícone Vetorial e Atalho .desktop (KDE Plasma / GNOME / XFCE)
echo "[4/5] Instalando ícone vetorial e atalho no menu de aplicativos..."
mkdir -p "$(dirname "${ICON_DST}")"
cp "${ICON_SRC}" "${ICON_DST}"
chmod 0644 "${ICON_DST}"

mkdir -p "$(dirname "${DESKTOP_DST}")"
cp "${DESKTOP_SRC}" "${DESKTOP_DST}"
chmod 0644 "${DESKTOP_DST}"

# Determinar diretório de aplicativos do usuário (~/.local/share/applications/)
if [ -n "$SUDO_USER" ] && [ "$SUDO_USER" != "root" ]; then
    TARGET_USER="$SUDO_USER"
    USER_HOME=$(getent passwd "$SUDO_USER" | cut -d: -f6)
else
    TARGET_USER="$USER"
    USER_HOME="$HOME"
fi

USER_APP_DIR="${USER_HOME}/.local/share/applications"
mkdir -p "${USER_APP_DIR}"
cp "${DESKTOP_SRC}" "${USER_APP_DIR}/ducksvantage.desktop"
chmod 0644 "${USER_APP_DIR}/ducksvantage.desktop"
if [ -n "$SUDO_USER" ] && [ "$SUDO_USER" != "root" ]; then
    chown -R "$TARGET_USER":"$TARGET_USER" "${USER_APP_DIR}/ducksvantage.desktop"
fi

echo "  • Atalho do sistema: ${DESKTOP_DST}"
echo "  • Atalho do usuário: ${USER_APP_DIR}/ducksvantage.desktop"

# Atualizar caches do sistema e do KDE Plasma 6
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
    update-desktop-database "${USER_APP_DIR}" >/dev/null 2>&1 || true
fi

echo "  • Atualizando cache do KDE Plasma (kbuildsycoca6)..."
if [ -n "$SUDO_USER" ] && [ "$SUDO_USER" != "root" ]; then
    sudo -u "$TARGET_USER" kbuildsycoca6 --noincremental >/dev/null 2>&1 || \
    sudo -u "$TARGET_USER" kbuildsycoca5 --noincremental >/dev/null 2>&1 || true
else
    kbuildsycoca6 --noincremental >/dev/null 2>&1 || \
    kbuildsycoca5 --noincremental >/dev/null 2>&1 || true
fi

# 5. Instalar e Ativar Regras UDEV e parâmetros WMI para Acesso Direto ao Kernel sem Sudo
echo "[5/5] Configurando regras UDEV universais em ${UDEV_RULE_DST}..."
mkdir -p /etc/udev/rules.d /etc/modprobe.d
cp "${UDEV_RULE_SRC}" "${UDEV_RULE_DST}"
chmod 0644 "${UDEV_RULE_DST}"
if [ -e /sys/module/lenovo_wmi_other/parameters/expose_all_fans ] || modinfo -p lenovo_wmi_other 2>/dev/null | grep -q expose_all_fans; then
    printf '%s\n' \
        '# Ducksvantage - Telemetria RPM e controles de ventoinha Lenovo WMI' \
        'options lenovo_wmi_other expose_all_fans=1 relax_fan_constraint=1' \
        > /etc/modprobe.d/99-ducksvantage.conf
    chmod 0644 /etc/modprobe.d/99-ducksvantage.conf
    if grep -q 'N' /sys/module/lenovo_wmi_other/parameters/expose_all_fans 2>/dev/null; then
        modprobe -r lenovo_wmi_other 2>/dev/null || true
        modprobe lenovo_wmi_other expose_all_fans=1 relax_fan_constraint=1 2>/dev/null || true
    fi
else
    rm -f /etc/modprobe.d/99-ducksvantage.conf 2>/dev/null || true
fi

# Aplicar permissões imediatas na sessão atual sem exigir reboot
chmod 0666 /sys/firmware/acpi/platform_profile 2>/dev/null || true
chmod 0666 /sys/class/platform-profile/*/profile 2>/dev/null || true
chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/conservation_mode 2>/dev/null || true
chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/rapid_charge 2>/dev/null || true
chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/fn_lock 2>/dev/null || true
chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/usb_charging 2>/dev/null || true
chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/touchpad 2>/dev/null || true
chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/fan_mode 2>/dev/null || true
chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/lcd_overdrive 2>/dev/null || true
chmod 0666 /sys/bus/platform/drivers/ideapad_acpi/VPC*/gpu_mode 2>/dev/null || true
chmod 0666 /sys/class/leds/*kbd_backlight*/brightness 2>/dev/null || true
chmod 0666 /sys/devices/system/cpu/intel_pstate/no_turbo 2>/dev/null || true
chmod 0666 /sys/devices/system/cpu/cpufreq/boost 2>/dev/null || true
chmod 0666 /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor 2>/dev/null || true
chmod 0666 /sys/devices/system/cpu/cpu*/cpufreq/energy_performance_preference 2>/dev/null || true
chmod 0666 /sys/class/powercap/intel-rapl*/constraint_*_power_limit_uw /sys/class/powercap/intel-rapl-mmio*/constraint_*_power_limit_uw 2>/dev/null || true
chmod 0666 /sys/bus/pci/devices/*/power/control 2>/dev/null || true
chmod 0666 /sys/class/power_supply/BAT*/charge_types /sys/class/power_supply/BAT*/charge_control_start_threshold /sys/class/power_supply/BAT*/charge_control_end_threshold 2>/dev/null || true
chmod 0666 /sys/class/firmware-attributes/*/attributes/*/current_value 2>/dev/null || true
chmod 0666 /sys/class/hwmon/hwmon*/pwm* /sys/class/hwmon/hwmon*/fan*_target 2>/dev/null || true
chmod 0666 /sys/class/net/*/device/power/control 2>/dev/null || true
chmod 0666 /sys/bus/usb/devices/*/power/wakeup 2>/dev/null || true
chmod 0666 /sys/class/backlight/*/brightness 2>/dev/null || true
for hdir in /sys/class/hidraw/hidraw*; do
    [ -f "$hdir/device/uevent" ] && grep -qi "048D" "$hdir/device/uevent" && chmod 0666 "/dev/$(basename "$hdir")" 2>/dev/null || true
done

if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
    udevadm trigger || true
fi

echo "====================================================================="
echo " [OK] Ducksvantage instalado com sucesso!"
echo "  • Comando no terminal:  ducksvantage"
echo "  • Menu de Aplicativos:  Ducksvantage (com ícone oficial)"
echo "  • Regras UDEV ativas:   ${UDEV_RULE_DST} (Zero senha root em execução)"
echo "====================================================================="

