# 更新日志（ZERON 薪莫愁）

本文件记录 **ZERON 薪莫愁** 二次开发层的版本变更；上游 `TencentCloud/Octop` 变更保留在根目录 [CHANGELOG.md](../CHANGELOG.md)（零修改，避免同步冲突）。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 与语义化版本。

---

## [0.1.0] - 2026-11-30

**上游基线**：`TencentCloud/Octop` [`v1.0.3b8`](https://github.com/TencentCloud/Octop/releases/tag/v1.0.3b8)（commit `3935f843`），上游文件 **0 修改（0-diff）**。

### 新增

- **品牌与视觉体系（ZERON 薪莫愁）**：
  - 以“薪”字几何徽标与科技蓝主色（`#1677ff`）+ 暖琥珀点缀（`#f59e0b`）替换全站 Favicon、横/竖版 Logo、PWA 图标、离线页、欢迎/任务/输入态虚拟形象与桌面端资源（`custom/dashboard/public/`、`custom/desktop/`）。
  - 全站默认主题切换为 `#1677ff`（覆盖 `/login`、`/setup` 与登录后页面），并通过 `custom/dashboard/src/i18n/` 接管品牌中英文文案，同时严格保护 CLI 命令与技术标识。
- **后端服务端扩展包（`custom/backend/`，`zeron-xmc-ext`）**：
  - 基于上游 `octop.extensions` Entry Point 注册 `zeron_xmc` 扩展，不改动 `src/octop/`、`pyproject.toml` 与 `uv.lock`。
  - 新增扩展 API：`GET /api/ext/branding`、`GET /api/ext/health`、`GET/PUT /api/ext/profile-extra`，并注入 `X-Platform: ZERON-XMC` 响应头。
  - 独立双引擎（SQLite / PostgreSQL）迁移器 `_ext_zeron_xmc_schema_version` 与扩展伴随表，内置备份恢复自愈钩子，不影响上游 `_schema_version == 26`。
  - 默认启用 PyPI 在线自升级拦截（`ZERON_XMC_DISABLE_SELF_UPDATE=true`），防止误覆盖为上游官方包。
  - 新增示例 Harness 插件模板 `custom/plugins/zeron-starter-plugin/`。
- **前端非侵入式叠加层（`custom/dashboard/`）与桌面端配置（`custom/desktop/`）**：
  - 外部 Vite 叠加配置 `custom/dashboard/vite.config.ts` 与独立 `tsconfig.json`，生产构建直接输出至 `src/octop/dashboard/`。
  - 新增「平台概览（ZERON 薪莫愁）」页面 `/zeron-overview` 与侧栏导航项 `ext-zeron-overview`（兼容侧栏自定义抽屉，避免后端 `400 unknown sidebar nav item`）。
  - Electron 桌面端叠加配置，屏蔽上游 `octop.cloud` 自动覆盖升级并保留渲染器 CSP SHA-256 哈希完整性。
- **DevOps、CI 门禁、部署叠加层与合规治理**：
  - 新增 `.github/workflows/fork-ci.yml`（上游改动预算门禁、`sync/*` 溯源校验、后端单测与 AGPL/GPL 阻断扫描、前端类型检查/构建/品牌断言）与 `.github/workflows/fork-upstream-watch.yml`（每周只读上游发布监控）。
  - 新增 `custom/Makefile.custom` 与多阶段容器/编排叠加层：`custom/deploy/Dockerfile.custom`（明确排除 AGPL-3.0 `knowledge-ocr` / `pymupdf`）、`docker-compose.custom.yml`、`helm-values.yaml`。
  - 新增 4 个 Windows PowerShell 运维与选择性同步脚本（`check-upstream-budget.ps1`、`triage-upstream-sync.ps1`、`sync-upstream-tag.ps1`、`cherry-pick-upstream-pr.ps1`）。
  - 新增 `custom/THIRD_PARTY_NOTICES.md`、`custom/patches/` 治理白名单及 `custom/README.md` 二开手册。
