"""Componentes Customizados v2 (st.components.v2) do GTFS Studio."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Dict, List, Optional

import streamlit as st

# ==============================================================================
# 1. COMPONENTE CCv2: BARRA SUPERIOR DE CONTEXTO DO ESTUDO & PIPELINE STEPPER
# ==============================================================================
_CONTEXT_STRIP_HTML = """
<div class="studio-strip" id="strip-root">
  <div class="strip-left">
    <div class="brand-mark">GTFS Studio</div>
    <div class="study-meta">
      <div class="study-top">
        <span class="study-badge" id="study-code"></span>
        <span class="study-modal" id="study-modal"></span>
        <span class="study-profile" id="study-profile"></span>
      </div>
      <div class="study-paths" id="study-paths"></div>
    </div>
  </div>
  <div class="strip-artifacts" id="strip-artifacts"></div>
</div>
"""

_CONTEXT_STRIP_CSS = """
* { box-sizing: border-box; }
.studio-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  background: var(--st-secondary-background-color, #131A26);
  border: 1px solid var(--st-border-color, #1E293B);
  border-left: 3px solid var(--st-primary-color, #3B82F6);
  border-radius: var(--st-base-radius, 6px);
  font-family: var(--st-font, 'IBM Plex Sans', sans-serif);
  color: var(--st-text-color, #E2E8F0);
}
.strip-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 240px;
}
.brand-mark {
  height: 34px;
  padding: 0 12px;
  border-radius: 6px;
  background: linear-gradient(135deg, var(--st-primary-color, #3B82F6), #1D4ED8);
  color: #FFFFFF;
  font-family: var(--st-heading-font, 'IBM Plex Sans', sans-serif);
  font-weight: 700;
  font-size: 13px;
  display: flex;
  align-items: center;
  justify-content: center;
  letter-spacing: 0.3px;
  white-space: nowrap;
  flex-shrink: 0;
}
.study-top {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.study-badge {
  font-family: var(--st-code-font, 'JetBrains Mono', monospace);
  font-size: 12px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 4px;
  background: rgba(59, 130, 246, 0.16);
  color: var(--st-primary-color, #60A5FA);
  border: 1px solid rgba(59, 130, 246, 0.35);
}
.study-modal {
  font-family: var(--st-code-font, 'JetBrains Mono', monospace);
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  padding: 2px 7px;
  border-radius: 4px;
  background: rgba(16, 185, 129, 0.14);
  color: #10B981;
  border: 1px solid rgba(16, 185, 129, 0.3);
}
.study-profile {
  font-size: 13px;
  font-weight: 600;
}
.study-paths {
  font-family: var(--st-code-font, 'JetBrains Mono', monospace);
  font-size: 11px;
  opacity: 0.72;
  margin-top: 2px;
}
.strip-artifacts {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.art-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 9px;
  border-radius: 4px;
  font-size: 11.5px;
  font-weight: 500;
  border: 1px solid var(--st-border-color, #1E293B);
  background: var(--st-background-color, #0B0F17);
  color: var(--st-text-color, #E2E8F0);
  cursor: default;
}
.art-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}
.art-ok .art-dot { background: #10B981; box-shadow: 0 0 6px rgba(16,185,129,0.55); }
.art-miss { opacity: 0.62; }
.art-miss .art-dot { background: #64748B; }
.art-size {
  font-family: var(--st-code-font, 'JetBrains Mono', monospace);
  font-size: 10.5px;
  opacity: 0.7;
}
"""

_CONTEXT_STRIP_JS = """
export default function(component) {
  const { data, parentElement } = component;
  if (!data) return;

  const codeEl = parentElement.querySelector("#study-code");
  const modalEl = parentElement.querySelector("#study-modal");
  const profEl = parentElement.querySelector("#study-profile");
  const pathsEl = parentElement.querySelector("#study-paths");
  const artsEl = parentElement.querySelector("#strip-artifacts");

  if (codeEl) codeEl.textContent = data.sufixo || "";
  if (modalEl) modalEl.textContent = data.modal || "SPPO";
  if (profEl) profEl.textContent = data.nome_perfil || "";
  if (pathsEl) pathsEl.textContent = `${data.base_dados || ""}  →  ${data.base_resultados || ""}`;

  if (artsEl) {
    artsEl.innerHTML = "";
    const items = data.artifacts || [];
    items.forEach((art) => {
      const pill = document.createElement("div");
      pill.className = `art-pill ${art.existe ? "art-ok" : "art-miss"}`;
      pill.title = art.existe ? `${art.caminho} (${art.modificado_em})` : `Não encontrado: ${art.caminho}`;

      const dot = document.createElement("span");
      dot.className = "art-dot";

      const lbl = document.createElement("span");
      lbl.textContent = art.rotulo_curto || art.rotulo;

      pill.appendChild(dot);
      pill.appendChild(lbl);

      if (art.existe && art.tamanho_fmt) {
        const sz = document.createElement("span");
        sz.className = "art-size";
        sz.textContent = art.tamanho_fmt;
        pill.appendChild(sz);
      }
      artsEl.appendChild(pill);
    });
  }
}
"""

_CONTEXT_STRIP_COMPONENT = st.components.v2.component(
    "gtfs_studio_context_strip",
    html=_CONTEXT_STRIP_HTML,
    css=_CONTEXT_STRIP_CSS,
    js=_CONTEXT_STRIP_JS,
)


def render_context_strip(
    *,
    nome_perfil: str,
    sufixo: str,
    modal: str,
    base_dados: str,
    base_resultados: str,
    artifacts: List[Dict[str, Any]],
    key: str = "global_context_strip",
):
    """Renderiza a barra contextual superior do GTFS Studio via CCv2."""
    return _CONTEXT_STRIP_COMPONENT(
        data={
            "nome_perfil": nome_perfil,
            "sufixo": sufixo,
            "modal": modal,
            "base_dados": base_dados,
            "base_resultados": base_resultados,
            "artifacts": artifacts,
        },
        key=key,
    )


# ==============================================================================
# 2. COMPONENTE CCv2: STUDIO EXECUTION CONSOLE (INTERATIVO, FILTRÁVEL, SEMÂNTICO)
# ==============================================================================
_CONSOLE_HTML = """
<div class="console-shell">
  <div class="console-toolbar">
    <div class="toolbar-left">
      <span class="status-pill" id="c-status">PRONTO</span>
      <span class="script-name" id="c-script"></span>
      <span class="elapsed-tag" id="c-elapsed"></span>
    </div>
    <div class="toolbar-right">
      <input type="text" id="c-search" class="c-search" placeholder="Filtrar linhas do log..." />
      <button type="button" class="c-btn active" data-filter="all">Todos (<span id="cnt-all">0</span>)</button>
      <button type="button" class="c-btn" data-filter="warn">Avisos (<span id="cnt-warn">0</span>)</button>
      <button type="button" class="c-btn" data-filter="err">Erros (<span id="cnt-err">0</span>)</button>
      <button type="button" class="c-btn copy-btn" id="c-copy">Copiar</button>
    </div>
  </div>
  <div class="console-body" id="c-body"></div>
</div>
"""

_CONSOLE_CSS = """
* { box-sizing: border-box; }
.console-shell {
  border: 1px solid var(--st-border-color, #1E293B);
  border-radius: var(--st-base-radius, 6px);
  overflow: hidden;
  background: var(--st-code-background-color, #090D14);
  font-family: var(--st-font, 'IBM Plex Sans', sans-serif);
}
.console-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 12px;
  background: var(--st-secondary-background-color, #131A26);
  border-bottom: 1px solid var(--st-border-color, #1E293B);
}
.toolbar-left, .toolbar-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.status-pill {
  font-family: var(--st-code-font, 'JetBrains Mono', monospace);
  font-size: 11px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 4px;
  letter-spacing: 0.4px;
}
.st-ok { background: rgba(16, 185, 129, 0.18); color: #10B981; border: 1px solid rgba(16,185,129,0.4); }
.st-err { background: rgba(239, 68, 68, 0.18); color: #EF4444; border: 1px solid rgba(239,68,68,0.4); }
.st-run { background: rgba(59, 130, 246, 0.18); color: #60A5FA; border: 1px solid rgba(59,130,246,0.4); }
.script-name {
  font-family: var(--st-code-font, 'JetBrains Mono', monospace);
  font-size: 12px;
  font-weight: 600;
  color: var(--st-text-color, #E2E8F0);
}
.elapsed-tag {
  font-family: var(--st-code-font, 'JetBrains Mono', monospace);
  font-size: 11.5px;
  opacity: 0.72;
  color: var(--st-text-color, #E2E8F0);
}
.c-search {
  font-family: var(--st-font, 'IBM Plex Sans', sans-serif);
  font-size: 12px;
  padding: 3px 8px;
  border-radius: 4px;
  border: 1px solid var(--st-border-color, #1E293B);
  background: var(--st-background-color, #0B0F17);
  color: var(--st-text-color, #E2E8F0);
  width: 170px;
}
.c-btn {
  font-family: var(--st-font, 'IBM Plex Sans', sans-serif);
  font-size: 11.5px;
  font-weight: 500;
  padding: 3px 8px;
  border-radius: 4px;
  border: 1px solid var(--st-border-color, #1E293B);
  background: var(--st-background-color, #0B0F17);
  color: var(--st-text-color, #E2E8F0);
  cursor: pointer;
}
.c-btn.active {
  border-color: var(--st-primary-color, #3B82F6);
  color: var(--st-primary-color, #60A5FA);
  background: rgba(59, 130, 246, 0.12);
}
.console-body {
  max-height: 360px;
  overflow-y: auto;
  padding: 10px 12px;
  font-family: var(--st-code-font, 'JetBrains Mono', monospace);
  font-size: 12px;
  line-height: 1.5;
  color: var(--st-text-color, #CBD5E1);
}
.log-line {
  white-space: pre-wrap;
  word-break: break-word;
  padding: 1px 4px;
  border-radius: 3px;
}
.lvl-ok { color: #10B981; }
.lvl-warn { color: #F59E0B; background: rgba(245, 158, 11, 0.07); }
.lvl-err { color: #EF4444; background: rgba(239, 68, 68, 0.09); font-weight: 500; }
.lvl-head { color: #60A5FA; font-weight: 600; }
"""

_CONSOLE_JS = """
export default function(component) {
  const { data, parentElement } = component;
  if (!data) return;

  const statusEl = parentElement.querySelector("#c-status");
  const scriptEl = parentElement.querySelector("#c-script");
  const elapsedEl = parentElement.querySelector("#c-elapsed");
  const bodyEl = parentElement.querySelector("#c-body");
  const searchEl = parentElement.querySelector("#c-search");
  const copyBtn = parentElement.querySelector("#c-copy");
  const cntAll = parentElement.querySelector("#cnt-all");
  const cntWarn = parentElement.querySelector("#cnt-warn");
  const cntErr = parentElement.querySelector("#cnt-err");
  const filterBtns = parentElement.querySelectorAll(".c-btn[data-filter]");

  const lines = data.lines || [];
  let activeFilter = "all";

  function classify(line) {
    const low = line.toLowerCase();
    if (low.includes("[erro]") || low.includes("erro:") || low.includes("traceback") || low.includes("falha") || low.includes("exception")) {
      return "err";
    }
    if (low.includes("[aviso]") || low.includes("aviso:") || low.includes("warning") || line.includes("⚠️")) {
      return "warn";
    }
    if (low.includes("[ok]") || line.includes("✓") || line.includes("✅") || low.includes("concluída com sucesso") || low.includes("concluido com sucesso")) {
      return "ok";
    }
    if (line.startsWith("===") || line.startsWith("---")) {
      return "head";
    }
    return "info";
  }

  const classified = lines.map((txt) => ({ txt, lvl: classify(txt) }));
  const nWarn = classified.filter((x) => x.lvl === "warn").length;
  const nErr = classified.filter((x) => x.lvl === "err").length;

  if (cntAll) cntAll.textContent = String(classified.length);
  if (cntWarn) cntWarn.textContent = String(nWarn);
  if (cntErr) cntErr.textContent = String(nErr);

  if (statusEl) {
    const st = data.status || "OK";
    statusEl.textContent = st === "OK" ? "CONCLUÍDO" : (st === "ERR" ? "FALHA" : "EXECUTANDO");
    statusEl.className = "status-pill " + (st === "OK" ? "st-ok" : (st === "ERR" ? "st-err" : "st-run"));
  }
  if (scriptEl) scriptEl.textContent = data.script_label || "";
  if (elapsedEl) elapsedEl.textContent = data.elapsed_str ? `· ${data.elapsed_str}` : "";

  function renderLines() {
    if (!bodyEl) return;
    const q = (searchEl ? searchEl.value : "").toLowerCase().trim();
    bodyEl.innerHTML = "";
    classified.forEach((item) => {
      if (activeFilter === "warn" && item.lvl !== "warn") return;
      if (activeFilter === "err" && item.lvl !== "err") return;
      if (q && !item.txt.toLowerCase().includes(q)) return;

      const div = document.createElement("div");
      div.className = `log-line lvl-${item.lvl}`;
      div.textContent = item.txt === "" ? " " : item.txt;
      bodyEl.appendChild(div);
    });
    bodyEl.scrollTop = bodyEl.scrollHeight;
  }

  filterBtns.forEach((btn) => {
    btn.onclick = () => {
      filterBtns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeFilter = btn.getAttribute("data-filter") || "all";
      renderLines();
    };
  });

  if (searchEl) {
    searchEl.oninput = () => renderLines();
  }

  if (copyBtn) {
    copyBtn.onclick = () => {
      navigator.clipboard?.writeText(lines.join("\\n"));
      copyBtn.textContent = "Copiado!";
      setTimeout(() => { copyBtn.textContent = "Copiar"; }, 1500);
    };
  }

  renderLines();
}
"""

_CONSOLE_COMPONENT = st.components.v2.component(
    "gtfs_studio_console",
    html=_CONSOLE_HTML,
    css=_CONSOLE_CSS,
    js=_CONSOLE_JS,
)


def render_studio_console(
    *,
    script_label: str,
    status: str,
    elapsed_str: str,
    lines: List[str],
    key: Optional[str] = None,
):
    """Renderiza o console interativo de logs do GTFS Studio (CCv2)."""
    return _CONSOLE_COMPONENT(
        data={
            "script_label": script_label,
            "status": status,
            "elapsed_str": elapsed_str,
            "lines": lines,
        },
        key=key,
    )
