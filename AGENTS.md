# DucksVantage — Project Guide

Universal Lenovo (Legion, LOQ, IdeaPad, Yoga) power/thermal/chassis manager for Linux (**PyQt6**, no Electron).

## Module Map (large files: use Serena / `ast-grep` / `rg` / line ranges)
- `main.py` (357 lines) — entrypoint, CLI flags (`--minimized`, `--status`, `--json`, `--waybar`, `--diagnostic`, `--profile`, `--conservation`, `--autostart`, `--install-udev`)
- `ui_main.py` (**1439 lines**) — main window, dashboard integration
- `core/backend.py` (**89 KB**) — hardware/sysfs/acpi/RAPL/hwmon/NVML backend
- `core/mixins/` — modular backend mixins
- `core/dbus_service.py`, `core/key_mapper.py` (Copilot F23), `core/models.py`, `core/permissions.py`, `core/qt_compat.py`, `core/settings.py`, `core/i18n.py`
- `ui/` — `dashboard.py` (33 KB), `tray_icon.py` (27 KB), `osd_overlay.py` (19 KB), `components.py`, `gauges.py`, `theme_tokens.py`, `tabs/`, `widgets/`
- `packaging/` — `PKGBUILD`, `ducksvantage.install`, `99-ducksvantage.rules`, `ducksvantage.desktop`, `build_*.sh`
- `tests/` — `unittest` suite (`test_feature_gating.py`, `test_fixes.py`, `test_mux_display_bios.py`, `test_new_features.py`, `test_user_fixes_v2.py`)

## Verification Commands (matches `.github/workflows/ci.yml`)
- Syntax: `python3 -m compileall -q main.py ui_main.py setup.py core ui`
- Tests: `QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v`

## Project Rules
- Use `PyQt6` (via `core/qt_compat.py` where used); never require `PySide6`.
- **Critical battery rule:** check PCI Runtime PM status before calling `nvidia-smi` or NVML so a sleeping NVIDIA GPU in `D3cold` is never woken up.
- Guard every `/sys/` read/write for unsupported hardware/missing nodes (feature gating across Lenovo models).
- Preserve `WindowDoesNotAcceptFocus` and `WindowTransparentForInput` on `ui/osd_overlay.py` so `Fn + Q` OSD never minimizes fullscreen games.
- Remember mutual exclusion: enabling `conservation_mode` disables `rapid_charge` and vice versa.
