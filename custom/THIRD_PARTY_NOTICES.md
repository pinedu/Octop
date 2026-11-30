# Third-Party Open Source Notices & License Compliance — ZERON 薪莫愁

> **Disclaimer**: This document summarizes the open-source license obligations and dependency compliance guardrails engineered into **ZERON 薪莫愁** (derived from `TencentCloud/Octop` `v1.0.3b8`). It is an engineering compliance notice and does not constitute formal legal advice; review with legal counsel prior to commercial distribution.

---

## 1. Upstream Base Project (`TencentCloud/Octop`)

- **Project**: [TencentCloud/Octop](https://github.com/TencentCloud/Octop) (base tag `v1.0.3b8`, commit `3935f843`)
- **License**: **MIT License**
- **Copyright**: `Copyright (c) 2026 Octop`
- **Compliance Action**: The upstream root [`LICENSE`](../LICENSE) file is preserved verbatim and MUST NOT be removed or altered in source or binary/container distributions.

---

## 2. Core Upstream Runtime Libraries (4 Sibling Packages)

Octop delegates agent execution, IM gateway protocols, long-term memory, and browser automation to four companion libraries declared in root `pyproject.toml`:

| Package | Repository | License | Notice |
|---|---|---|---|
| `octop-harness` | [TencentCloud/octop-harness](https://github.com/TencentCloud/octop-harness) | **MIT** | Permissive; copyright & MIT notice preserved with installed wheel metadata. |
| `octop-gateway` | [TencentCloud/octop-gateway](https://github.com/TencentCloud/octop-gateway) | **MIT** | Permissive; copyright & MIT notice preserved with installed wheel metadata. |
| `octop-memory` | [TencentCloud/octop-memory](https://github.com/TencentCloud/octop-memory) | **MIT** | Permissive; copyright & MIT notice preserved with installed wheel metadata. |
| `octop-browser` | [TencentCloud/octop-browser](https://github.com/TencentCloud/octop-browser) | **MIT** | Permissive; copyright & MIT notice preserved with installed wheel metadata. |

---

## 3. Subdirectory Heterogeneous Licenses in Upstream Tree

### 3.1 Built-in Expert Library (`src/octop/infra/agents/experts/library/`)

- **License**: **Apache License 2.0**
- **License File**: [`src/octop/infra/agents/experts/library/LICENSE`](../src/octop/infra/agents/experts/library/LICENSE)
- **Compliance Obligations (Apache-2.0 §4 & §6)**:
  1. Preserve `src/octop/infra/agents/experts/library/LICENSE` verbatim in every redistribution.
  2. If any file inside `src/octop/infra/agents/experts/library/` is ever modified, prominent notices stating that the file was changed (with date and modifying party) MUST be attached (§4(b)). Currently **ZERON 薪莫愁** keeps this directory 0-diff untouched.
  3. Apache-2.0 §6 does **not** grant permission to use licensor trade names, trademarks, or service marks.

### 3.2 Built-in Subagent Library (`src/octop/infra/agents/subagents/library/`)

- **Origin**: Sourced from [agency-agents](https://github.com/agency-agents/agency-agents) (per `src/octop/infra/agents/subagents/library/README.md`).
- **License**: **MIT License**
- **Compliance Action**: Preserved unmodified with original attribution.

---

## 4. Weak-Copyleft Runtime Dependencies (`ldap3` and Other Dynamic LGPL-3.0 Packages)

- **Primary Package**: `ldap3>=2.9.1` (declared in root `pyproject.toml`, Copyright Giovanni Cannata, **LGPL-3.0**)
- **Additional Verified Transitive/Core LGPL-3.0 Dynamic Packages**: `psycopg` / `psycopg-binary` / `psycopg-pool`, `edge-tts`, `python-telegram-bot` (via `octop-gateway`), and optional `pynput` (when `--extra desktop` is installed).
- **Compliance Policy**:
  - All LGPL-3.0 packages above are consumed exclusively as **unmodified, dynamically imported standard Python packages** in `.venv` / container `site-packages`, permitting commercial and proprietary extensions without copyleft propagation to **ZERON 薪莫愁**.
  - Do **not** vendor or modify LGPL package source files inside this repository. If any LGPL library itself were ever modified, the modified library source would need to be distributed under LGPL-3.0 with its license text intact.

---

## 5. Explicit Exclusion Policy — `knowledge-ocr` / `pymupdf` (`fitz`, AGPL-3.0)

- **Upstream Optional Extra**: `[project.optional-dependencies].knowledge-ocr` in root `pyproject.toml` includes **`pymupdf>=1.24`** (import names `pymupdf` / `fitz`), distributed under **GNU AGPL-3.0** (or commercial Artifex Software license).
- **Risk**: Bundling or enabling `pymupdf` in a closed-source commercial or network-accessible SaaS deployment without a commercial Artifex license triggers AGPL-3.0 strong network copyleft obligations across the entire application.
- **ZERON 薪莫愁 Mandatory Policy**:
  1. **Excluded everywhere**: `uv sync --inexact`, `custom/Makefile.custom`, and **both `lite` and `full` variants** of `custom/deploy/Dockerfile.custom` **EXPLICITLY EXCLUDE** `--extra knowledge-ocr`.
  2. **Automated CI & Build Enforcement**:
     - `.github/workflows/fork-ci.yml` (`custom-backend` job) fails CI if `fitz`, `pymupdf`, or any AGPL / pure-GPL Python package is installed.
     - `custom/deploy/Dockerfile.custom` executes a build-time Python assertion guaranteeing `find_spec('fitz') is None and find_spec('pymupdf') is None`.
     - `make -f custom/Makefile.custom check-license-custom` provides the same check locally.
  3. **Approved Alternatives (if PDF OCR/rendering is needed later)**:
     - Replace `pymupdf` in an isolated custom plugin/service with a permissively licensed PDF renderer such as `pypdfium2` (Apache-2.0 / BSD-3-Clause) + `rapidocr` (Apache-2.0), **OR**
     - Procure a commercial license directly from Artifex Software before enabling `pymupdf`.

---

## 6. Major Frontend & Backend Permissive Dependencies

- **Backend**: FastAPI (MIT), Starlette (BSD-3-Clause), Uvicorn (BSD-3-Clause), Pydantic (MIT), Click (BSD-3-Clause), LangChain Core / LangGraph (MIT), Playwright (Apache-2.0), Cryptography (Apache-2.0 / BSD-3-Clause), Psycopg 3 (LGPL-3.0 dynamic dependency — same dynamic-import policy as `ldap3`), Pillow (MIT-CMU), pypdf (BSD-3-Clause).
- **Frontend**: React 18 (MIT), TypeScript (Apache-2.0), Vite 6 (MIT), Ant Design 5 (MIT), Lucide React (ISC), Monaco Editor (MIT), xterm.js (MIT), Mermaid (MIT), i18next (MIT).

> Note: `psycopg` / `psycopg-binary` (declared in root `pyproject.toml`) is also licensed under **LGPL-3.0** and is consumed solely as an unmodified dynamically imported Python dependency alongside `ldap3`.

---

## 7. Trademark & White-Label Separation

Neither the **MIT License** nor the **Apache License 2.0** grants any rights to use the trademarks, logos, mascots, or brand names of **Tencent**, **TencentCloud (腾讯云)**, or **Octop**. **ZERON 薪莫愁** replaces all user-facing brand marks, logos, favicons, mascots, product titles, and upstream website links via `custom/dashboard/` and `custom/desktop/` while preserving all required upstream copyright and license notices in source and distribution metadata.
