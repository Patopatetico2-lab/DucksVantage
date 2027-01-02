"""
Mixin de Analisador de Armazenamento e Limpeza Segura de Espaço em Disco (core/mixins/storage_cleaner.py).
Mapeia partições físicas (com deduplicação de subvolumes Btrfs), pastas pesadas na Home e
caches seguros em allowlist (Lixeira, miniaturas, Pacman/AUR/APT/DNF, journal, coredumps, Flatpak e logs Proton).
"""

import datetime
import glob
import os
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Tuple

import psutil

from core.i18n import tr


def _format_bytes(num_bytes: int) -> str:
    """Formata bytes em unidade legível (B, KB, MB, GB, TB)."""
    val = float(max(0, int(num_bytes or 0)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            if unit in ("B", "KB"):
                return f"{int(round(val))} {unit}"
            return f"{val:.2f} {unit}" if val < 10 else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.1f} TB"


def _fast_dir_size(path: str, max_entries: int = 45000, timeout_s: float = 1.0) -> int:
    """Soma o tamanho real de uma pasta sem seguir symlinks, sem cruzar filesystems e com limite de tempo."""
    if not path or not os.path.exists(path):
        return 0
    try:
        root_stat = os.lstat(path)
    except OSError:
        return 0
    if not os.path.isdir(path):
        return int(root_stat.st_size)

    root_dev = root_stat.st_dev
    total = 0
    count = 0
    deadline = time.monotonic() + max(0.1, float(timeout_s))
    stack = [path]
    while stack:
        if count >= max_entries or time.monotonic() > deadline:
            break
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    count += 1
                    if count >= max_entries:
                        break
                    try:
                        st = entry.stat(follow_symlinks=False)
                        if st.st_dev != root_dev:
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        else:
                            total += int(st.st_size)
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def _force_remove_tree(target_dir: str) -> None:
    """Remove árvore de diretórios ajustando permissões read-only (0555/0444) antes de tentar novamente."""

    def _fix_and_retry(func, fpath, _exc):
        try:
            parent = os.path.dirname(fpath)
            if parent and os.path.isdir(parent) and not os.path.islink(parent):
                os.chmod(parent, 0o700)
            if not os.path.islink(fpath):
                os.chmod(fpath, 0o700)
            func(fpath)
        except OSError:
            pass

    if sys.version_info >= (3, 12):
        shutil.rmtree(target_dir, onexc=_fix_and_retry)
    else:
        shutil.rmtree(target_dir, onerror=_fix_and_retry)


def _clear_directory_contents(path: str) -> Tuple[int, int]:
    """Remove conteúdo de um diretório seguro de cache/lixeira do usuário sem apagar o diretório raiz."""
    removed_files = 0
    errors = 0
    if not path or not os.path.isdir(path) or os.path.islink(path):
        return 0, 0
    try:
        entries = list(os.scandir(path))
    except OSError:
        return 0, 1
    for entry in entries:
        try:
            if entry.is_symlink() or entry.is_file(follow_symlinks=False):
                try:
                    os.unlink(entry.path)
                except PermissionError:
                    if not entry.is_symlink():
                        os.chmod(path, 0o700)
                        os.chmod(entry.path, 0o700)
                    os.unlink(entry.path)
                removed_files += 1
            elif entry.is_dir(follow_symlinks=False):
                _force_remove_tree(entry.path)
                removed_files += 1
        except OSError:
            errors += 1
    return removed_files, errors


class StorageCleanerMixin:
    """Analisador de armazenamento e limpeza segura (allowlist) para Linux."""

    def _storage_target_specs(self) -> List[Dict[str, Any]]:
        """Define alvos seguros e conhecidos (allowlist) de limpeza no Linux."""
        home = os.path.expanduser("~")
        return [
            {
                "id": "trash",
                "title": "Lixeira do Usuário",
                "category": "Sistema",
                "description": "Arquivos já apagados aguardando esvaziamento da Lixeira.",
                "paths": [os.path.join(home, ".local/share/Trash/files"), os.path.join(home, ".local/share/Trash/info")],
                "requires_root": False,
                "safe_default": True,
                "mode": "clear_dirs",
            },
            {
                "id": "thumbnails",
                "title": "Cache de Miniaturas (Thumbnails)",
                "category": "Cache",
                "description": "Pré-visualizações antigas de imagens e vídeos (recriadas automaticamente).",
                "paths": [os.path.join(home, ".cache/thumbnails")],
                "requires_root": False,
                "safe_default": True,
                "mode": "clear_dirs",
            },
            {
                "id": "pacman_cache",
                "title": "Cache de Pacotes Instalados (Pacman)",
                "category": "Pacotes",
                "description": "Remove instaladores .pkg.tar.zst já instalados de /var/cache/pacman/pkg (não desinstala programas).",
                "paths": ["/var/cache/pacman/pkg"],
                "requires_root": True,
                "safe_default": True,
                "mode": "pacman_cache",
            },
            {
                "id": "aur_cache",
                "title": "Cache de Compilação AUR (yay / paru)",
                "category": "Pacotes",
                "description": "Arquivos temporários de build e tarballs antigos do yay/paru.",
                "paths": [os.path.join(home, ".cache/yay"), os.path.join(home, ".cache/paru")],
                "requires_root": False,
                "safe_default": True,
                "mode": "clear_dirs",
            },
            {
                "id": "apt_cache",
                "title": "Cache de Pacotes APT",
                "category": "Pacotes",
                "description": "Pacotes .deb já instalados armazenados em /var/cache/apt/archives.",
                "paths": ["/var/cache/apt/archives"],
                "requires_root": True,
                "safe_default": True,
                "mode": "apt_clean",
            },
            {
                "id": "dnf_cache",
                "title": "Cache de Pacotes DNF",
                "category": "Pacotes",
                "description": "Remove pacotes .rpm e metadados antigos em cache de /var/cache/dnf.",
                "paths": ["/var/cache/dnf"],
                "requires_root": True,
                "safe_default": True,
                "mode": "dnf_clean",
            },
            {
                "id": "journal_logs",
                "title": "Logs Antigos do Sistema (systemd journal)",
                "category": "Logs",
                "description": "Rotaciona e reduz logs antigos do journalctl mantendo apenas os últimos 50 MB.",
                "paths": ["/var/log/journal"],
                "requires_root": True,
                "safe_default": True,
                "mode": "journal_vacuum",
                "min_bytes": 100 * 1024 * 1024,
            },
            {
                "id": "coredumps",
                "title": "Relatórios de Crash (Coredumps)",
                "category": "Logs",
                "description": "Dumps de memória de programas que travaram no passado.",
                "paths": ["/var/lib/systemd/coredump"],
                "requires_root": True,
                "safe_default": True,
                "mode": "clear_root_dir",
            },
            {
                "id": "dev_caches",
                "title": "Caches de Desenvolvimento (pip / uv / npm / go / cargo)",
                "category": "Desenvolvimento",
                "description": "Downloads e artefatos em cache de ferramentas dev (não apaga projetos).",
                "paths": [
                    os.path.join(home, ".cache/pip"),
                    os.path.join(home, ".cache/uv"),
                    os.path.join(home, ".cache/npm"),
                    os.path.join(home, ".npm/_cacache"),
                    os.path.join(home, ".cache/yarn"),
                    os.path.join(home, ".cache/pnpm"),
                    os.path.join(home, ".cache/go-build"),
                ],
                "requires_root": False,
                "safe_default": True,
                "mode": "clear_dirs",
            },
            {
                "id": "flatpak_unused",
                "title": "Runtimes Flatpak Não Utilizados",
                "category": "Pacotes",
                "description": "Remove bibliotecas Flatpak órfãs que nenhum app instalado utiliza mais.",
                "paths": [],
                "requires_root": False,
                "safe_default": True,
                "mode": "flatpak_unused",
            },
            {
                "id": "browser_caches",
                "title": "Cache Temporário de Navegadores",
                "category": "Cache",
                "description": "Apenas cache de páginas (Chrome, Brave, Firefox, Vivaldi). Não apaga senhas, histórico nem favoritos.",
                "paths": [
                    os.path.join(home, ".cache/google-chrome"),
                    os.path.join(home, ".cache/chromium"),
                    os.path.join(home, ".cache/BraveSoftware"),
                    os.path.join(home, ".cache/mozilla/firefox"),
                    os.path.join(home, ".cache/vivaldi"),
                    os.path.join(home, ".cache/zen"),
                ],
                "requires_root": False,
                "safe_default": False,
                "mode": "clear_dirs",
            },
            {
                "id": "gpu_shaders",
                "title": "Cache de Shaders GPU (Mesa / NVIDIA)",
                "category": "Jogos",
                "description": "Caches gráficos compilados (serão recompilados ao abrir jogos novamente).",
                "paths": [
                    os.path.join(home, ".cache/mesa_shader_cache"),
                    os.path.join(home, ".cache/mesa_shader_cache_db"),
                    os.path.join(home, ".cache/nvidia"),
                    os.path.join(home, ".nv/ComputeCache"),
                ],
                "requires_root": False,
                "safe_default": False,
                "mode": "clear_dirs",
            },
            {
                "id": "steam_shadercache",
                "title": "Steam Shader Cache (Pré-compilados)",
                "category": "Jogos",
                "description": "Shaders pré-baixados pela Steam (saves em compatdata NÃO são tocados; Steam pode baixar de novo).",
                "paths": [
                    os.path.join(home, ".local/share/Steam/steamapps/shadercache"),
                    os.path.join(home, ".steam/steam/steamapps/shadercache"),
                ],
                "requires_root": False,
                "safe_default": False,
                "mode": "clear_dirs",
            },
            {
                "id": "proton_logs",
                "title": "Logs de Debug Proton / Steam (~/steam-*.log)",
                "category": "Jogos",
                "description": "Arquivos gigantes de log gerados por PROTON_LOG=1 na pasta pessoal.",
                "paths": [home],
                "glob_pattern": "steam-*.log",
                "requires_root": False,
                "safe_default": True,
                "mode": "glob_files",
            },
        ]

    def _detect_flatpak_unused_scopes(self) -> Tuple[int, int]:
        """Retorna (qtd_user, qtd_system) de runtimes Flatpak não utilizados."""
        if not shutil.which("flatpak"):
            return 0, 0

        def _count_scope(scope_flag: str) -> int:
            try:
                res = subprocess.run(
                    ["flatpak", "uninstall", scope_flag, "--unused", "--assumeno"],
                    capture_output=True, text=True, timeout=3.0,
                )
                txt = (res.stdout or "") + "\n" + (res.stderr or "")
                if "Nothing unused to uninstall" in txt or "Nada sem uso" in txt:
                    return 0
                matches = re.findall(r"^\s*\d+\.\s+\S+", txt, re.MULTILINE)
                return len(matches)
            except Exception:
                return 0

        return _count_scope("--user"), _count_scope("--system")

    def _detect_flatpak_unused_count(self) -> int:
        u_cnt, s_cnt = self._detect_flatpak_unused_scopes()
        return u_cnt + s_cnt

    def scan_storage_usage(self) -> Dict[str, Any]:
        """
        Analisa partições montadas, maiores pastas ocupando espaço na Home e em ~/.cache,
        e calcula o espaço recuperável em caches seguros do Linux.
        """
        # 1) Discos físicos / pools reais (deduplica subvolumes Btrfs e ignora /boot, /var/*, /srv, /root)
        partitions: List[Dict[str, Any]] = []
        seen_devs = set()
        seen_pools = set()
        skip_fs = {"tmpfs", "devtmpfs", "squashfs", "overlay", "proc", "sysfs", "cgroup", "cgroup2", "efivarfs", "fuse.portal", "autofs"}
        skip_exact_mounts = {"/root", "/srv", "/tmp", "/var", "/var/cache", "/var/log", "/var/tmp", "/opt"}
        skip_prefixes = ("/boot", "/efi", "/snap/", "/var/lib/docker/", "/run/user/")
        try:
            raw_parts = list(psutil.disk_partitions(all=False))
            # Prioriza "/" e depois "/home" para que a raiz vença na deduplicação de subvolumes Btrfs
            raw_parts.sort(key=lambda p: (0 if p.mountpoint == "/" else (1 if p.mountpoint == "/home" else 2), len(p.mountpoint)))
            for part in raw_parts:
                if part.fstype.lower() in skip_fs:
                    continue
                mp = part.mountpoint
                if mp in skip_exact_mounts or any(mp == pref or mp.startswith(pref.rstrip("/") + "/") for pref in skip_prefixes):
                    continue
                try:
                    du = shutil.disk_usage(mp)
                    if du.total <= 0:
                        continue
                    dev_key = os.path.realpath(part.device) if part.device.startswith("/dev/") else mp
                    pool_sig = (int(du.total), int(du.free // (64 * 1024 * 1024)))
                    if dev_key in seen_devs or pool_sig in seen_pools:
                        continue
                    seen_devs.add(dev_key)
                    seen_pools.add(pool_sig)
                    pct = round((du.used / float(du.total)) * 100.0, 1)
                    partitions.append({
                        "mountpoint": mp,
                        "device": part.device,
                        "fstype": part.fstype,
                        "total_bytes": du.total,
                        "used_bytes": du.used,
                        "free_bytes": du.free,
                        "percent": pct,
                        "used_human": _format_bytes(du.used),
                        "free_human": _format_bytes(du.free),
                        "total_human": _format_bytes(du.total),
                    })
                except OSError:
                    continue
        except Exception:
            pass

        # 2) Alvos limpáveis seguros
        cleanable_items: List[Dict[str, Any]] = []
        total_cleanable = 0
        safe_cleanable = 0
        for spec in self._storage_target_specs():
            mode = spec["mode"]
            if mode == "flatpak_unused":
                u_cnt, s_cnt = self._detect_flatpak_unused_scopes()
                unused_cnt = u_cnt + s_cnt
                if unused_cnt > 0:
                    cleanable_items.append({
                        "id": spec["id"],
                        "title": tr(spec["title"]),
                        "category": tr(spec["category"]),
                        "description": tr(f"{unused_cnt} runtime(s) órfão(s) detectado(s) — {spec['description']}"),
                        "path": "flatpak",
                        "size_bytes": 0,
                        "size_human": f"{unused_cnt} item(s)",
                        "requires_root": bool(s_cnt > 0),
                        "safe_default": True,
                    })
                continue

            if mode == "glob_files":
                pattern = spec.get("glob_pattern", "")
                matched_files: List[str] = []
                sz = 0
                for base_dir in spec["paths"]:
                    if not pattern or not os.path.isdir(base_dir):
                        continue
                    for fpath in glob.glob(os.path.join(base_dir, pattern)):
                        try:
                            if os.path.isfile(fpath) and not os.path.islink(fpath):
                                sz += int(os.lstat(fpath).st_size)
                                matched_files.append(fpath)
                        except OSError:
                            continue
                min_b = int(spec.get("min_bytes", 1 * 1024 * 1024))
                if not matched_files or sz < min_b:
                    continue
                total_cleanable += sz
                if spec["safe_default"]:
                    safe_cleanable += sz
                cleanable_items.append({
                    "id": spec["id"],
                    "title": tr(spec["title"]),
                    "category": tr(spec["category"]),
                    "description": tr(spec["description"]),
                    "path": matched_files[0],
                    "size_bytes": sz,
                    "size_human": _format_bytes(sz),
                    "requires_root": False,
                    "safe_default": bool(spec["safe_default"]),
                })
                continue

            # Deduplicar symlinks (ex.: ~/.steam/steam -> ~/.local/share/Steam)
            unique_paths: List[str] = []
            seen_real = set()
            for p in spec["paths"]:
                if os.path.exists(p):
                    rp = os.path.realpath(p)
                    if rp not in seen_real:
                        seen_real.add(rp)
                        unique_paths.append(p)
            if not unique_paths:
                continue

            sz = sum(_fast_dir_size(p, max_entries=35000, timeout_s=0.6) for p in unique_paths)
            min_b = int(spec.get("min_bytes", 1 * 1024 * 1024))
            if sz < min_b:
                continue

            # Para journal_logs, espaço efetivamente recuperável é o excedente acima de 50 MB
            reclaim_sz = max(0, sz - 50 * 1024 * 1024) if mode == "journal_vacuum" else sz
            if reclaim_sz < 1024 * 1024:
                continue

            total_cleanable += reclaim_sz
            if spec["safe_default"]:
                safe_cleanable += reclaim_sz
            cleanable_items.append({
                "id": spec["id"],
                "title": tr(spec["title"]),
                "category": tr(spec["category"]),
                "description": tr(spec["description"]),
                "path": unique_paths[0],
                "size_bytes": reclaim_sz,
                "size_human": _format_bytes(reclaim_sz),
                "requires_root": bool(spec["requires_root"]),
                "safe_default": bool(spec["safe_default"]),
            })

        cleanable_items.sort(key=lambda x: x["size_bytes"], reverse=True)

        # 3) Onde está o espaço pesado (>= 1 GB, máx 4 itens) — resolve pastas gamer/usuário em vez de '.local' opaco
        home = os.path.expanduser("~")
        candidates: List[Dict[str, Any]] = []
        counted_realpaths = set()

        smart_groups = [
            (
                "Jogos Instalados (Steam)",
                [
                    os.path.join(home, ".local/share/Steam/steamapps/common"),
                    os.path.join(home, ".steam/steam/steamapps/common"),
                ],
                True,
            ),
            (
                "Prefixos Proton / Wine (Steam)",
                [
                    os.path.join(home, ".local/share/Steam/steamapps/compatdata"),
                    os.path.join(home, ".steam/steam/steamapps/compatdata"),
                ],
                False,
            ),
            (
                "Aplicativos Flatpak",
                [os.path.join(home, ".local/share/flatpak")],
                False,
            ),
            (
                "Jogos (Heroic / Lutris)",
                [
                    os.path.join(home, "Games"),
                    os.path.join(home, ".local/share/lutris"),
                    os.path.join(home, ".var/app/com.heroicgameslauncher.hgl"),
                ],
                False,
            ),
            (
                "Containers & Máquinas Virtuais",
                [
                    os.path.join(home, ".local/share/containers"),
                    os.path.join(home, ".local/share/gnome-boxes"),
                ],
                False,
            ),
        ]

        for label, group_paths, list_top_children in smart_groups:
            group_sz = 0
            primary_path = ""
            for gp in group_paths:
                if not os.path.isdir(gp):
                    continue
                rp = os.path.realpath(gp)
                if rp in counted_realpaths:
                    continue
                counted_realpaths.add(rp)
                if not primary_path:
                    primary_path = gp
                group_sz += _fast_dir_size(gp, max_entries=35000, timeout_s=0.45)
            if group_sz > 0 and primary_path:
                display_name = tr(label)
                if list_top_children and group_sz >= 500 * 1024 * 1024:
                    top_sub: List[Tuple[int, str]] = []
                    try:
                        for sub in os.scandir(primary_path):
                            if sub.is_dir(follow_symlinks=False):
                                s_sz = _fast_dir_size(sub.path, max_entries=10000, timeout_s=0.15)
                                if s_sz >= 500 * 1024 * 1024:
                                    top_sub.append((s_sz, sub.name))
                    except OSError:
                        pass
                    top_sub.sort(reverse=True)
                    if top_sub:
                        sample_names = ", ".join(name for _s, name in top_sub[:2])
                        display_name = tr(f"{label} — {sample_names}")
                candidates.append({
                    "name": display_name,
                    "path": primary_path,
                    "is_dir": True,
                    "size_bytes": group_sz,
                    "size_human": _format_bytes(group_sz),
                })

        try:
            for entry in os.scandir(home):
                try:
                    if entry.is_symlink() or entry.name in (".local", ".cache"):
                        continue
                    rp = os.path.realpath(entry.path)
                    if rp in counted_realpaths:
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        sz = _fast_dir_size(entry.path, max_entries=25000, timeout_s=0.3)
                    else:
                        sz = int(entry.stat(follow_symlinks=False).st_size)
                    if sz >= 500 * 1024 * 1024:
                        counted_realpaths.add(rp)
                        candidates.append({
                            "name": entry.name,
                            "path": entry.path,
                            "is_dir": entry.is_dir(follow_symlinks=False),
                            "size_bytes": sz,
                            "size_human": _format_bytes(sz),
                        })
                except OSError:
                    continue
        except OSError:
            pass

        candidates.sort(key=lambda x: x["size_bytes"], reverse=True)
        gb_items = [c for c in candidates if c["size_bytes"] >= 1024 ** 3][:4]
        top_home_dirs = gb_items if gb_items else [c for c in candidates if c["size_bytes"] >= 500 * 1024 * 1024][:3]
        max_home_sz = top_home_dirs[0]["size_bytes"] if top_home_dirs else 1
        for item in top_home_dirs:
            item["bar_pct"] = max(4, min(100, int(round((item["size_bytes"] / float(max_home_sz)) * 100.0))))

        return {
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            "partitions": partitions,
            "cleanable_items": cleanable_items,
            "top_home_dirs": top_home_dirs,
            "top_cache_dirs": [],
            "total_cleanable_bytes": total_cleanable,
            "total_cleanable_human": _format_bytes(total_cleanable),
            "safe_cleanable_bytes": safe_cleanable,
            "safe_cleanable_human": _format_bytes(safe_cleanable),
        }

    def clean_storage_targets(
        self, target_ids: List[str], allow_elevation: bool = True
    ) -> Tuple[bool, str, int]:
        """
        Executa limpeza segura apenas em target_ids pertencentes à allowlist conhecida.
        Retorna (sucesso, mensagem_resumo, bytes_liberados).
        """
        if not target_ids:
            return False, tr("Nenhum item selecionado para limpeza."), 0

        spec_map = {s["id"]: s for s in self._storage_target_specs()}
        valid_ids = [tid for tid in dict.fromkeys(target_ids) if tid in spec_map]
        if not valid_ids:
            return False, tr("Nenhum alvo válido selecionado."), 0

        freed_total = 0
        ok_labels: List[str] = []
        err_labels: List[str] = []
        root_cmds: List[Tuple[str, str, List[str]]] = []  # (label, cmd, paths_for_size_measure)

        for tid in valid_ids:
            spec = spec_map[tid]
            mode = spec["mode"]
            label = tr(spec["title"])
            paths = [p for p in spec["paths"] if os.path.exists(p)]

            if mode == "glob_files":
                pattern = spec.get("glob_pattern", "")
                removed_any = False
                for base_dir in paths:
                    if not pattern or not os.path.isdir(base_dir):
                        continue
                    for fpath in glob.glob(os.path.join(base_dir, pattern)):
                        try:
                            if os.path.isfile(fpath) and not os.path.islink(fpath):
                                fsz = int(os.lstat(fpath).st_size)
                                os.unlink(fpath)
                                freed_total += max(0, fsz)
                                removed_any = True
                        except OSError:
                            continue
                if removed_any:
                    ok_labels.append(label)

            elif mode == "clear_dirs":
                seen_real = set()
                before = 0
                cleaned_any = False
                for p in paths:
                    rp = os.path.realpath(p)
                    if rp in seen_real:
                        continue
                    seen_real.add(rp)
                    before += _fast_dir_size(p, max_entries=35000, timeout_s=0.6)
                    _rem, _err = _clear_directory_contents(p)
                    cleaned_any = True
                after = sum(_fast_dir_size(p, max_entries=35000, timeout_s=0.5) for p in paths if os.path.exists(p))
                freed_total += max(0, before - after)
                if cleaned_any:
                    ok_labels.append(label)

            elif mode == "flatpak_unused":
                if shutil.which("flatpak"):
                    u_cnt, s_cnt = self._detect_flatpak_unused_scopes()
                    if u_cnt > 0:
                        try:
                            res = subprocess.run(
                                ["flatpak", "uninstall", "--user", "--unused", "-y", "--noninteractive"],
                                capture_output=True, text=True, timeout=90,
                            )
                            if res.returncode == 0:
                                ok_labels.append(label)
                            else:
                                err_labels.append(label)
                        except Exception:
                            err_labels.append(label)
                    if s_cnt > 0:
                        root_cmds.append(
                            (label, "flatpak uninstall --system --unused -y --noninteractive 2>/dev/null || true", [])
                        )
                    if u_cnt == 0 and s_cnt == 0:
                        ok_labels.append(label)

            elif mode == "pacman_cache":
                # Remove todos os instaladores .pkg.tar* em cache (nunca desinstala pacotes do sistema)
                root_cmds.append(
                    (label, "find /var/cache/pacman/pkg -mindepth 1 -maxdepth 1 -exec rm -rf -- {} + 2>/dev/null || true", paths)
                )

            elif mode == "apt_clean":
                root_cmds.append((
                    label,
                    "apt-get clean 2>/dev/null || true; "
                    "find /var/cache/apt/archives -maxdepth 1 -type f -name '*.deb' -delete 2>/dev/null || true; "
                    "find /var/cache/apt/archives/partial -mindepth 1 -exec rm -rf -- {} + 2>/dev/null || true",
                    paths,
                ))

            elif mode == "dnf_clean":
                root_cmds.append((
                    label,
                    "dnf clean all -y 2>/dev/null || true; "
                    "find /var/cache/dnf -mindepth 1 -maxdepth 1 -exec rm -rf -- {} + 2>/dev/null || true",
                    paths,
                ))

            elif mode == "journal_vacuum":
                if shutil.which("journalctl"):
                    root_cmds.append(
                        (label, "journalctl --rotate 2>/dev/null || true; journalctl --vacuum-size=50M 2>/dev/null || true", paths)
                    )

            elif mode == "clear_root_dir":
                root_cmds.append(
                    (label, "find /var/lib/systemd/coredump -mindepth 1 -maxdepth 1 -exec rm -rf -- {} + 2>/dev/null || true", paths)
                )

        # Executa comandos que exigem root em um único pkexec
        if root_cmds:
            if not allow_elevation and os.geteuid() != 0:
                err_labels.append(tr("Itens do sistema exigem senha de administrador"))
            else:
                before_root = sum(
                    _fast_dir_size(p, max_entries=35000, timeout_s=0.6)
                    for _lbl, _cmd, plist in root_cmds for p in plist if os.path.exists(p)
                )
                joined = " ; ".join(cmd for _lbl, cmd, _plist in root_cmds)
                try:
                    if os.geteuid() == 0:
                        res = subprocess.run(["sh", "-c", joined], capture_output=True, text=True, timeout=90)
                    elif shutil.which("pkexec"):
                        res = subprocess.run(["pkexec", "sh", "-c", joined], capture_output=True, text=True, timeout=120)
                    else:
                        res = None
                    if res is not None and res.returncode == 0:
                        after_root = sum(
                            _fast_dir_size(p, max_entries=35000, timeout_s=0.6)
                            for _lbl, _cmd, plist in root_cmds for p in plist if os.path.exists(p)
                        )
                        freed_total += max(0, before_root - after_root)
                        for lbl, _cmd, _plist in root_cmds:
                            ok_labels.append(lbl)
                    else:
                        err_labels.append(tr("Limpeza administrativa cancelada ou sem permissão"))
                except Exception:
                    err_labels.append(tr("Erro ao executar limpeza administrativa"))

        if not ok_labels and err_labels:
            return False, "; ".join(err_labels), freed_total

        freed_str = _format_bytes(freed_total)
        msg = tr(f"Limpeza concluída! Espaço liberado: {freed_str}.")
        if err_labels:
            msg += f" ({tr('Avisos')}: {'; '.join(err_labels)})"
        return True, msg, freed_total
