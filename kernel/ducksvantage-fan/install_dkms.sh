#!/usr/bin/env bash
set -euo pipefail

PKG_NAME="ducksvantage-fan"
PKG_VER="2.7.0"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DST_DIR="/usr/src/${PKG_NAME}-${PKG_VER}"

if [ "$(id -u)" -ne 0 ]; then
    echo "Execute como root: sudo $0" >&2
    exit 1
fi

if ! command -v dkms >/dev/null 2>&1; then
    echo "[ERRO] dkms não encontrado. Instale o pacote 'dkms' e os headers do kernel." >&2
    exit 1
fi

mkdir -p "$DST_DIR"
install -m 0644 "$SRC_DIR/ducksvantage_fan.c" "$SRC_DIR/Makefile" "$SRC_DIR/dkms.conf" "$SRC_DIR/LICENSE" "$DST_DIR/"

if dkms status -m "$PKG_NAME" -v "$PKG_VER" 2>/dev/null | grep -q "$PKG_NAME"; then
    dkms remove -m "$PKG_NAME" -v "$PKG_VER" --all || true
fi

dkms add -m "$PKG_NAME" -v "$PKG_VER"
dkms build -m "$PKG_NAME" -v "$PKG_VER"
dkms install -m "$PKG_NAME" -v "$PKG_VER"

install -Dm644 "$SRC_DIR/ducksvantage-fan.conf" /etc/modules-load.d/ducksvantage-fan.conf

if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
    udevadm trigger --subsystem-match=platform || true
fi

modprobe ducksvantage_fan || true
chmod 0666 /sys/bus/platform/drivers/ducksvantage_fan/*/fan_fullspeed /sys/devices/platform/ducksvantage_fan/fan_fullspeed 2>/dev/null || true

echo "[OK] Módulo DKMS ${PKG_NAME} ${PKG_VER} instalado e carregado."
