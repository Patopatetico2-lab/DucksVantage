/**
 * DucksVantage — Website interactions (docs/js/main.js)
 * Theme toggle, interactive Qt6 simulator, battery estimator,
 * CLI/Waybar tabs, install tabs, and clipboard copy feedback.
 */

document.addEventListener("DOMContentLoaded", () => {
  initThemeToggle();
  initSimulator();
  initBatteryCalculator();
  initTerminalTabs();
  initInstallTabs();
  initCopyButtons();
});

/* Theme toggle (matte dark default, optional light mode) */
function initThemeToggle() {
  const btn = document.getElementById("themeToggle");
  if (!btn) return;

  btn.addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme") || "dark";
    const next = current === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem("ducksvantage-theme", next);
    } catch (_) {}
  });
}

/* Interactive Dashboard Simulator */
function initSimulator() {
  const cpuVal = document.getElementById("sim-cpu-val");
  const cpuTag = document.getElementById("sim-cpu-tag");
  const cpuClock = document.getElementById("sim-cpu-clock");
  const cpuTemp = document.getElementById("sim-cpu-temp");
  const cpuCircle = document.getElementById("sim-cpu-circle");

  const gpuVal = document.getElementById("sim-gpu-val");
  const gpuTag = document.getElementById("sim-gpu-tag");
  const gpuWatt = document.getElementById("sim-gpu-watt");
  const gpuTemp = document.getElementById("sim-gpu-temp");
  const gpuCircle = document.getElementById("sim-gpu-circle");

  const ramVal = document.getElementById("sim-ram-val");
  const ramFree = document.getElementById("sim-ram-free");
  const ramCircle = document.getElementById("sim-ram-circle");

  const osd = document.getElementById("sim-osd");
  const osdTitle = document.getElementById("osd-title");
  const osdDesc = document.getElementById("osd-desc");
  const osdIcon = document.getElementById("osd-icon");

  let osdTimer = null;

  const profiles = {
    quiet: {
      name: "Modo Silencioso",
      desc: "low-power · menor ruído",
      icon: "assets/icons/thermal_quiet.svg",
      cls: "active-quiet",
      border: "#3291df",
      cpu: { pct: 9, tag: "low-power", clock: "2.1 GHz", temp: "42°C", offset: 257 },
      gpu: { pct: 0, tag: "D3cold", watt: "0 W", temp: "38°C", offset: 283 },
      ram: { used: 4.8, free: 11.2, offset: 198 },
    },
    balanced: {
      name: "Modo Equilibrado",
      desc: "balanced · uso diário",
      icon: "assets/icons/thermal_balanced.svg",
      cls: "active-balanced",
      border: "#38b272",
      cpu: { pct: 24, tag: "balanced", clock: "3.8 GHz", temp: "52°C", offset: 215 },
      gpu: { pct: 32, tag: "NVML", watt: "45 W", temp: "54°C", offset: 192 },
      ram: { used: 6.2, free: 9.8, offset: 173 },
    },
    performance: {
      name: "Modo Desempenho",
      desc: "performance · jogos",
      icon: "assets/icons/thermal_performance.svg",
      cls: "active-performance",
      border: "#e04640",
      cpu: { pct: 68, tag: "performance", clock: "4.7 GHz", temp: "68°C", offset: 91 },
      gpu: { pct: 82, tag: "NVML", watt: "105 W", temp: "71°C", offset: 51 },
      ram: { used: 9.8, free: 6.2, offset: 110 },
    },
    "max-power": {
      name: "Max-Power",
      desc: "max-power · teto EC + fans altos",
      icon: "assets/icons/thermal_max_power.svg",
      cls: "active-max-power",
      border: "#d99b26",
      cpu: { pct: 92, tag: "max-power", clock: "5.1 GHz", temp: "78°C", offset: 23 },
      gpu: { pct: 97, tag: "TGP Max", watt: "115 W", temp: "74°C", offset: 9 },
      ram: { used: 12.4, free: 3.6, offset: 64 },
    },
  };

  const buttons = document.querySelectorAll(".thermal-btn");
  let activeMode = "balanced";

  function applyMode(mode, notifyOsd = true) {
    const p = profiles[mode];
    if (!p) return;
    activeMode = mode;

    buttons.forEach((b) => {
      b.className = "thermal-btn";
      if (b.dataset.mode === mode) b.classList.add(p.cls);
    });

    if (cpuVal) cpuVal.textContent = `${p.cpu.pct}%`;
    if (cpuTag) cpuTag.textContent = p.cpu.tag;
    if (cpuClock) cpuClock.textContent = p.cpu.clock;
    if (cpuTemp) cpuTemp.textContent = p.cpu.temp;
    if (cpuCircle) cpuCircle.style.strokeDashoffset = p.cpu.offset;

    if (gpuVal) gpuVal.textContent = `${p.gpu.pct}%`;
    if (gpuTag) gpuTag.textContent = p.gpu.tag;
    if (gpuWatt) gpuWatt.textContent = p.gpu.watt;
    if (gpuTemp) gpuTemp.textContent = p.gpu.temp;
    if (gpuCircle) gpuCircle.style.strokeDashoffset = p.gpu.offset;

    if (ramVal) ramVal.textContent = `${p.ram.used.toFixed(1)} GB`;
    if (ramFree) ramFree.textContent = `LIVRE ${p.ram.free.toFixed(1)} GB`;
    if (ramCircle) ramCircle.style.strokeDashoffset = p.ram.offset;

    if (notifyOsd && osd) {
      if (osdTitle) osdTitle.textContent = p.name;
      if (osdDesc) osdDesc.textContent = p.desc;
      if (osdIcon) osdIcon.src = p.icon;
      osd.style.borderColor = p.border;
      osd.classList.add("show");
      if (osdTimer) clearTimeout(osdTimer);
      osdTimer = setTimeout(() => osd.classList.remove("show"), 2600);
    }
  }

  buttons.forEach((btn) => {
    btn.addEventListener("click", () => applyMode(btn.dataset.mode, true));
  });

  const conservation = document.getElementById("toggle-conservation");
  const rapid = document.getElementById("toggle-rapid");
  const touchpad = document.getElementById("toggle-touchpad");
  const copilot = document.getElementById("toggle-copilot");
  const eco = document.getElementById("toggle-eco");
  const rgb = document.getElementById("toggle-rgb");

  if (conservation && rapid) {
    conservation.addEventListener("change", () => {
      if (conservation.checked) {
        rapid.checked = false;
        showToast("Modo Conservação ativado: carga limitada em ~80%.");
      } else {
        showToast("Limite de 80% desativado.");
      }
    });
    rapid.addEventListener("change", () => {
      if (rapid.checked) {
        conservation.checked = false;
        showToast("Carga Rápida ativada (Conservação desligada).");
      } else {
        showToast("Carga Rápida desativada.");
      }
    });
  }

  if (touchpad) {
    touchpad.addEventListener("change", () => {
      showToast(touchpad.checked ? "Touchpad travado." : "Touchpad liberado.");
    });
  }

  if (copilot) {
    copilot.addEventListener("change", () => {
      showToast(copilot.checked ? "Tecla Copilot (F23) remapeada para mudo no PipeWire." : "Tecla Copilot no comportamento padrão.");
    });
  }

  if (eco) {
    eco.addEventListener("change", () => {
      if (eco.checked) {
        applyMode("quiet", true);
        if (conservation) conservation.checked = true;
        if (rapid) rapid.checked = false;
        showToast("Modo Viagem ativo: GPU em D3cold, Turbo off e PL1 15W.");
      } else {
        applyMode("balanced", true);
        showToast("Modo Viagem desativado.");
      }
    });
  }

  if (rgb) {
    rgb.addEventListener("change", () => {
      showToast(rgb.checked ? "RGB reativo sincronizado com o perfil térmico." : "RGB reativo pausado.");
    });
  }

  // Subtle CPU sensor jitter so the preview feels alive
  setInterval(() => {
    const p = profiles[activeMode];
    if (!p || !cpuVal) return;
    const delta = Math.floor(Math.random() * 5) - 2;
    const val = Math.max(2, Math.min(99, p.cpu.pct + delta));
    cpuVal.textContent = `${val}%`;
  }, 2600);
}

/* Battery Health Estimator (wires #calc-months-slider properly) */
function initBatteryCalculator() {
  const slider = document.getElementById("calc-months-slider");
  const monthsVal = document.getElementById("calc-months-val");
  const badPctEl = document.getElementById("calc-bad-pct");
  const badWhEl = document.getElementById("calc-bad-wh");
  const badBar = document.getElementById("calc-bad-bar");
  const winPctEl = document.getElementById("calc-win-pct");
  const winWhEl = document.getElementById("calc-win-wh");
  const winBar = document.getElementById("calc-win-bar");

  if (!slider) return;
  const designWh = 80.0;

  function update() {
    const months = Number(slider.value) || 18;
    if (monthsVal) monthsVal.textContent = months === 1 ? "1 mês" : `${months} meses`;

    // Conservative illustrative decay model
    const badPct = Math.round(Math.max(55, 100 - months * 1.15));
    const winPct = Math.round(Math.max(82, 100 - months * 0.39));

    if (badPctEl) badPctEl.textContent = `${badPct}%`;
    if (badWhEl) badWhEl.textContent = `${((designWh * badPct) / 100).toFixed(1)} Wh`;
    if (badBar) badBar.style.width = `${badPct}%`;

    if (winPctEl) winPctEl.textContent = `${winPct}%`;
    if (winWhEl) winWhEl.textContent = `${((designWh * winPct) / 100).toFixed(1)} Wh`;
    if (winBar) winBar.style.width = `${winPct}%`;
  }

  slider.addEventListener("input", update);
  update();
}

/* CLI / Waybar Showcase Tabs */
function initTerminalTabs() {
  const tabs = document.querySelectorAll(".term-tab");
  const screen = document.getElementById("terminal-screen");
  if (!screen || !tabs.length) return;

  const outputs = {
    status: `<span class="t-dim">$ ducksvantage --status</span>
<span class="t-blue">DucksVantage v2.5.0</span> — Diagnóstico de Hardware &amp; ACPI
Hardware:      Lenovo Legion / LOQ
Drivers:       ideapad_acpi + lenovo-wmi-gamezone
Perfis:        quiet, balanced, performance, <span class="t-amber">max-power</span>
Perfil ativo:  <span class="t-amber">max-power</span>
CPU:           58°C · 5.10 GHz
GPU:           62°C · 115 W (ativa)
Conservação:   <span class="t-green">ON (~80%)</span>
Regras UDEV:   <span class="t-green">OK</span> (/etc/udev/rules.d/99-ducksvantage.rules)
OSD Fn+Q:      Wayland / X11 ativo`,

    waybar: `<span class="t-dim">$ ducksvantage --waybar</span>
{
  <span class="t-blue">"text"</span>: <span class="t-green">"MAX 58°C/62°C"</span>,
  <span class="t-blue">"tooltip"</span>: <span class="t-green">"Ducksvantage • Perfil: MAX-POWER\\nCPU: 58°C • 5100 MHz\\nGPU: 62°C • 115.0W\\nBateria: 79% (AC)"</span>,
  <span class="t-blue">"class"</span>: <span class="t-amber">"max-power"</span>
}`,

    diagnostic: `<span class="t-dim">$ ducksvantage --diagnostic</span>
<span class="t-blue">Diagnóstico de Hardware (v2.5.0)</span>
[<span class="t-green">OK</span>] Permissões UDEV (/sys/firmware/acpi/platform_profile)
[<span class="t-green">OK</span>] GPU NVIDIA sem trava de 20W
[<span class="t-green">OK</span>] CPU Turbo Boost habilitado
[<span class="t-green">OK</span>] power-profiles-daemon sincronizado
[<span class="t-amber">AVISO</span>] Jogo aberto usando iGPU? Nenhuma instância ativa.`,

    profile: `<span class="t-dim">$ ducksvantage --profile max-power</span>
[ACPI] platform_profile -&gt; <span class="t-amber">max-power</span>
[WMI]  Alvos térmicos e rotação de fan atualizados
[OSD]  Overlay Fn+Q notificado (sem roubar foco)
<span class="t-green">Perfil 'max-power' aplicado.</span>`,

    conservation: `<span class="t-dim">$ ducksvantage --conservation on</span>
[BAT]  conservation_mode -&gt; 1 (ThinkPad: limiares thinkpad_acpi)
[INFO] Carga Rápida desativada automaticamente
<span class="t-green">Limite de carga em ~80% ativado.</span>`,
  };

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      tabs.forEach((t) => {
        t.classList.remove("active");
        t.setAttribute("aria-selected", "false");
      });
      tab.classList.add("active");
      tab.setAttribute("aria-selected", "true");
      const out = outputs[tab.dataset.cmd];
      if (out) screen.innerHTML = out;
    });
  });
}

/* Installation Tabs */
function initInstallTabs() {
  const tabs = document.querySelectorAll(".install-tab");
  const panels = document.querySelectorAll(".install-panel");

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      tabs.forEach((t) => {
        t.classList.remove("active");
        t.setAttribute("aria-selected", "false");
      });
      panels.forEach((p) => p.classList.remove("active"));

      tab.classList.add("active");
      tab.setAttribute("aria-selected", "true");
      const target = document.getElementById(tab.dataset.install);
      if (target) target.classList.add("active");
    });
  });
}

/* Copy Buttons (Hero quick command + Install tabs) */
function initCopyButtons() {
  document.querySelectorAll(".copy-btn").forEach((btn) => {
    let timer = null;
    btn.addEventListener("click", async () => {
      let text = btn.dataset.copy || "";
      if (!text && btn.id === "copyInstallBtn") {
        const active = document.querySelector(".install-panel.active .install-cmd");
        text = active ? (active.dataset.raw || active.textContent.trim()) : "";
      }
      if (!text) return;

      try {
        await navigator.clipboard.writeText(text);
        const label = btn.querySelector("span");
        const orig = label ? label.textContent : "";
        const copiedText = btn.dataset.copiedLabel || "Copiado";
        if (label) label.textContent = copiedText;
        btn.classList.add("copied");
        showToast("Comando copiado.");
        if (timer) clearTimeout(timer);
        timer = setTimeout(() => {
          if (label) label.textContent = btn.dataset.copyLabel || orig;
          btn.classList.remove("copied");
        }, 1800);
      } catch (_) {}
    });
  });
}

/* Toast Notification */
let toastTimer = null;
function showToast(message) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = message;
  el.classList.add("show");
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
}
