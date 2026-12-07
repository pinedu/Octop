# ZERON 薪莫愁 — 二次开发与运维手册

**ZERON 薪莫愁** 基于上游开源项目 [`TencentCloud/Octop`](https://github.com/TencentCloud/Octop)（当前基线 `v1.0.3b8`）构建，采用 **“零改上游源码 + `custom/` 隔离叠加层”** 架构，确保长期平滑升级与选择性同步上游更新，几乎零合并冲突。

- **Fork 仓库**：`pinedu/Octop`（默认分支 `custom/main`；`main` 保持为上游 `TencentCloud/Octop:main` 的纯净只读镜像）
- **当前版本**：见 [`custom/VERSION`](VERSION)（变更记录见 [`custom/CHANGELOG.md`](CHANGELOG.md)）
- **开源合规与许可证说明**：见 [`custom/THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)

---

## 1. 目录边界与零冲突原则

| 区域 | 所有权 | 修改规则 |
|---|---|---|
| `src/octop/`、`dashboard/`、`desktop/`、`deploy/`、`pyproject.toml`、`uv.lock`、`CHANGELOG.md`、`.github/workflows/<上游>.yml` | 上游 `TencentCloud/Octop` | **禁止直接修改（0-diff）**；仅通过 `sync/*` 分支同步上游更新。确有万不得已的 1–5 行钩子，须先登记至 [`custom/patches/upstream-touch-allowlist.txt`](patches/upstream-touch-allowlist.txt)。 |
| `custom/**` 与 `.github/workflows/fork-*.yml` | **ZERON 薪莫愁** | 所有二开代码、样式、图标、扩展 API、插件、Docker/Compose/Helm 叠加层、同步脚本均集中于此。 |

```text
custom/
├── VERSION / CHANGELOG.md / README.md / THIRD_PARTY_NOTICES.md
├── Makefile.custom                     # 常用开发/测试/构建命令入口
├── backend/                            # 独立 Python 扩展包 (zeron-xmc-ext -> octop.extensions)
├── plugins/                            # Harness 插件 (tool / skill / hook / channel)
├── dashboard/                          # 前端 Vite 叠加层、主题令牌、i18n 覆写、品牌素材、业务页面
├── desktop/                            # Electron 桌面端叠加配置与图标资源
├── deploy/                             # Dockerfile.custom / docker-compose.custom.yml / helm-values.yaml
├── patches/                            # 兜底上游改动白名单（默认为空）
└── scripts/                            # PowerShell 门禁与上游选择性同步脚本
```

---

## 2. 快速开始与日常开发命令

> **关键注意事项（`uv 0.10+` 必读）**  
> 根目录执行普通 `uv run ...` 会按根 `uv.lock` 执行精确同步，**自动卸载**通过 `uv pip install -e ./custom/backend` 安装的 `zeron-xmc-ext` 扩展包！  
> **规则**：同步根依赖务必用 **`uv sync --inexact`**；运行后端/测试务必用 **`uv run --no-sync ...`**（或设置 `UV_NO_SYNC=1`）。

### 2.1 初始化开发环境

**PowerShell（Windows 推荐）：**

```powershell
# 1. 同步上游 Python 依赖（--inexact + local-embedding 内置本地向量能力）并安装 ZERON 薪莫愁后端扩展
uv sync --inexact --extra local-embedding
uv pip install --no-deps -e ./custom/backend

# 2. 预置内置中文向量模型（BAAI/bge-small-zh-v1.5），启动后知识库开箱即用
uv run --no-sync python -m zeron_xmc.knowledge_bootstrap --ensure-local

# 3. 安装前端依赖（遵循 dashboard/.npmrc 官方源，切勿用路径镜像污染 package-lock.json）
Push-Location dashboard
npm ci
Pop-Location
```

**GNU Make（Git Bash / WSL / Linux / macOS）：**

```bash
make -f custom/Makefile.custom install-custom
```

### 2.2 日常启动、测试与构建对照表

| 场景 | Make 命令 | PowerShell 等效命令 |
|---|---|---|
| 启动后端（加载 `zeron_xmc`） | `make -f custom/Makefile.custom dev-backend-custom` | `uv run --no-sync octop run` |
| 启动前端热更新（自定义配置） | `make -f custom/Makefile.custom dev-frontend-custom` | `Push-Location dashboard; npx vite --host --config ../custom/dashboard/vite.config.ts; Pop-Location` |
| 前端 TypeScript 检查 | `make -f custom/Makefile.custom typecheck-custom` | `Push-Location dashboard; npx tsc -p ../custom/dashboard/tsconfig.json --noEmit; Pop-Location` |
| 前端生产构建（输出至 `src/octop/dashboard/`） | `make -f custom/Makefile.custom build-frontend-custom` | `Push-Location dashboard; $env:NODE_ENV="production"; $env:NODE_OPTIONS="--max-old-space-size=4096"; npx vite build --config ../custom/dashboard/vite.config.ts; Pop-Location` |
| 后端代码检查（Ruff） | `make -f custom/Makefile.custom lint-backend-custom` | `uv run --no-sync ruff check custom/backend custom/plugins` |
| 后端自定义单测 | `make -f custom/Makefile.custom test-backend-custom` | `uv run --no-sync pytest custom/backend/tests -v` |
| AGPL 合规扫描 | `make -f custom/Makefile.custom check-license-custom` | `uv run --no-sync python -c "import importlib.util; assert importlib.util.find_spec('fitz') is None"` |
| 全量自定义 + 上游兼容门禁 | `make -f custom/Makefile.custom test-all-custom` | 依次执行以上校验 + `uv run --no-sync pytest tests/unit/infra/test_extensions.py tests/unit/db/test_db_pool.py -q` |
| 本地检查上游改动预算 | — | `.\custom\scripts\check-upstream-budget.ps1` |

---

## 3. 二次开发扩展指南

### 3.1 新增后端 API 与自有数据库表

所有后端扩展位于 `custom/backend/src/zeron_xmc/`，通过 `custom/backend/pyproject.toml` 中的 `[project.entry-points."octop.extensions"]` 自动被上游加载：

1. **新增 REST 接口**：在 `custom/backend/src/zeron_xmc/api/routes.py` 的 `APIRouter` 上添加路由（统一使用 `/api/ext/...` 前缀），通过 `Depends(current_user)` 与 `Depends(get_server)` 复用上游鉴权与服务容器。若接口需要免 JWT 或在首次初始化向导期间访问，同步登记到 `extension.py` 的 `public_paths()`。
   - 已有内置扩展接口：`GET /api/ext/branding`、`GET /api/ext/health`、`GET/PUT /api/ext/profile-extra`。
   - **禁止**在 `configure_app()` 中注册通配路由 `/{full_path:path}`，否则会遮蔽上游 `/api/docs`。
2. **新增自有数据库表**：
   - **严禁**往 `src/octop/infra/db/migrations/` 追加 `027_*.sql`（上游测试锁定 `_schema_version == 26` 且升级时必然号段冲突）。
   - 在 `custom/backend/src/zeron_xmc/db/migrations/` 下成对新增 `00N_xxx.sql`（SQLite）和 `00N_xxx.pg.sql`（PostgreSQL），表名使用 `ext_zeron_xmc_*` 前缀，外键引用 `users(id)` 或资源字符串 ID（如 `agent_id`、`thread_id`），由独立版本表 `_ext_zeron_xmc_schema_version` 管理。
   - 避免在 SQL 迁移中使用 PostgreSQL `DO $$ ... END $$;` 或 SQLite Trigger，以兼容上游 `_split_sql_statements` 解析器。
3. **新增 Agent 工具 / 技能 / 拦截钩子 / IM 渠道**：优先编写 Harness 插件放在 `custom/plugins/<plugin-id>/`，通过 `octop plugin install ./custom/plugins/<plugin-id>` 安装，参考 `custom/plugins/zeron-starter-plugin/`。
4. **配置项与环境变量**：支持在 `~/.octop/config.json` 的 `"zeron_xmc"` 节点或通过 `ZERON_XMC_*` 环境变量覆盖：
   - 品牌与更新：`ZERON_XMC_BRAND_NAME`、`ZERON_XMC_PRIMARY_COLOR`、`ZERON_XMC_DISABLE_SELF_UPDATE=true`、`ZERON_XMC_EXTRA_CORS_ORIGINS`。
   - **企业交付管控（默认全部开启）**：
     - `ZERON_XMC_DISABLE_SETUP_WIZARD=true`：完全移除 `/setup` 初始化向导并禁用数据库/模型初始化接口，启动时自动静默绑定预设数据库。
     - `ZERON_XMC_BOOTSTRAP_ADMIN_USERNAME` / `ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD`：由运维预置初始管理员账号（亦可执行 `uv run --no-sync python -m zeron_xmc.bootstrap --password <强密码>`），打开系统直接进入 `/login`。
     - `ZERON_XMC_STRICT_MODEL_ACCESS=true`：模型能力默认拒绝，禁止普通用户查看 `/api/providers` 供应商信息；仅可使用管理员在「管理 → 模型授权」（`/admin/model-grants`）中按**单个用户**或**用户分组**动态分配的模型。
     - `ZERON_XMC_MINIMAL_USER_PERMISSIONS=true`：首次建库时将默认普通用户角色模板收敛为极简业务能力（**对话 / 专家 / 知识库 / 连接器**），其余能力由管理员按需授权。
     - `ZERON_XMC_AUTO_ENABLE_KNOWLEDGE=true` & `ZERON_XMC_KNOWLEDGE_EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5`：本地向量依赖与默认中文 ONNX 向量模型直接预置进镜像与开发环境（AGPL-free），首次启动自动完成权重落地、`pgvector` 扩展启用与知识库开启，用户无需手动安装或下载即可直接使用（管理员后续仍可在后台切换模型或关闭）。
5. **桌面客户端（C/S 企业客户端模式）**：
   - `custom/scripts/build-desktop-win.ps1` 默认构建轻量企业客户端（不打包本地 Python/SQLite，不弹出初始化向导），启动直连中心服务端 `/login`；支持打包期预置中心地址：
     ```powershell
     .\custom\scripts\build-desktop-win.ps1 -ServerUrl "https://ai.your-company.com"
     ```
   - 如确需开发调试本地单机 sidecar，可显式传入 `-LocalSidecar`。

### 3.2 新增前端页面、侧栏导航与样式/图标定制

所有前端二开位于 `custom/dashboard/`，由 `custom/dashboard/vite.config.ts` 在构建和开发期自动合并到上游 `dashboard/`：

1. **新增顶层业务页面**：
   - 在 `custom/dashboard/src/pages/<PageName>/index.tsx` 新建页面，复用上游 `<PageShell>`（`@/layouts/PageShell`）和 `request()`（`@/api/request`），参考 `custom/dashboard/src/pages/ZeronOverview/`。
   - 在 `custom/dashboard/src/registry/customRoutes.tsx` 注册路由、`pathToKey` 和预加载器。
   - 在 `custom/dashboard/src/registry/customNav.tsx` 注册侧栏导航项（`ext-*` 前缀）。`overrides/layouts/sidebarNavLayout.ts` 会自动将自定义导航键与上游侧栏自定义抽屉隔离，避免触发后端 `400 unknown sidebar nav item`。
2. **修改全局样式与主题令牌**：
   - 编辑 `custom/dashboard/src/styles/custom-tokens.css`（在 `overrides/main.tsx` 中最后导入，优先级高于上游 `theme-vars.css` / `layout.css`）。注意 Ant Design 5 的类名前缀是 `.octop-*` 而非 `.ant-*`。
   - 调整默认品牌色请修改 `custom/dashboard/overrides/styles/appearanceStorage.ts` 与 `vite.config.ts` 中的首屏颜色替换。
3. **修改文案（i18n）**：
   - 仅编辑 `custom/dashboard/src/i18n/zh.override.json` 与 `en.override.json`，**切勿修改**上游 `dashboard/src/locales/*.json`（高频冲突文件）。
4. **替换品牌 Logo、Favicon 与吉祥物图标**：
   - 将同名文件放入 `custom/dashboard/public/`（如 `favico.svg`、`logo_horizontal_dark.png`、`logo_horizontal_white.png`、`pwa-512.png`、`octop-mascot-*.png`），Vite 叠加插件会在打包前自动合并覆盖上游 `dashboard/public/` 并正确生成 Workbox PWA 缓存哈希。

---

## 4. 容器化与集群部署（叠加层）

所有部署文件位于 `custom/deploy/`，上游 `deploy/` 保持零修改：

- **构建自定义镜像（自动排除 AGPL-3.0 `pymupdf` / `knowledge-ocr`）**：
  ```bash
  # full 变体（含浏览器/虚拟桌面/本地向量，不含 AGPL knowledge-ocr）
  docker build -f custom/deploy/Dockerfile.custom -t ghcr.io/pinedu/octop-zeron-xmc:0.1.0 .

  # lite 变体（精简镜像）
  docker build -f custom/deploy/Dockerfile.custom --build-arg OCTOP_IMAGE_VARIANT=lite -t ghcr.io/pinedu/octop-zeron-xmc:0.1.0-lite .
  ```
- **Docker Compose 叠加启动**：
  ```bash
  docker compose \
    -f deploy/docker/docker-compose.yml \
    -f custom/deploy/docker-compose.custom.yml \
    up -d --build
  ```
- **Kubernetes Helm 叠加部署**：
  ```bash
  helm upgrade --install zeron-xmc deploy/helm/octop \
    -n zeron-xmc --create-namespace \
    -f custom/deploy/helm-values.yaml
  ```
- **内网隔离建议**：生产环境可设置 `OCTOP_PORTAL_ORIGIN=""` 禁用公网市场（或指向内网私有市场），`Dockerfile.custom` 已默认注入 `ZERON_XMC_DISABLE_SELF_UPDATE=true` 禁止一键覆盖回上游 PyPI 包。

---

## 5. 上游选择性同步操作手册（Playbook A & B）

> **铁律**：
> 1. 仅从上游 `main` 的正式 Release Tag 同步，**不要追踪 `upstream/develop` 全量合并**（`develop` 存在未发布迁移折叠）。
> 2. 上游标签隔离在 `refs/upstream-tags/*`，**切勿执行 `git push origin --tags`**（避免意外推送 `v*` 标签）。Fork 自有发布标签请使用 `fork-v*` 前缀（如 `fork-v0.1.0`）。
> 3. `sync/upstream-*` 合并 PR 进 `custom/main` 时**必须使用 Merge Commit（`gh pr merge --merge`），严禁 Squash**！Squash 会丢弃上游父指针导致后续同步反复冲突。

### Playbook A：按上游 Release Tag 升级（推荐每 2–4 周或每个稳定版）

```powershell
# 1. 只读分诊：查看提交数、CHANGELOG 变更、DB 迁移、依赖变动与潜在文件重叠
.\custom\scripts\triage-upstream-sync.ps1 -TargetTag v1.0.3

# 2. 执行 --no-ff 合并到临时分支 sync/upstream-v1.0.3（自动同步 mirror 分支 main）
.\custom\scripts\sync-upstream-tag.ps1 -TargetTag v1.0.3

# 3. 本地验证环境与全量测试（务必使用 --inexact 与 --no-sync！）
uv sync --inexact
uv pip install -e ./custom/backend
uv run --no-sync ruff check custom/backend custom/plugins
uv run --no-sync pytest custom/backend/tests -v
uv run --no-sync pytest tests/unit/infra/test_extensions.py tests/unit/db/test_db_pool.py -q
Push-Location dashboard; npm ci; npx tsc -p ../custom/dashboard/tsconfig.json --noEmit; $env:NODE_OPTIONS="--max-old-space-size=4096"; npx vite build --config ../custom/dashboard/vite.config.ts; Pop-Location

# 4. 推送并提交 PR（亦可直接在第 2 步传入 -CreatePr），CI 通过后务必用 --merge 合并：
gh pr merge --merge --delete-branch
```

若合并时发生锁文件冲突（切勿使用 `merge=ours`）：
- `uv.lock`：先解决 `pyproject.toml` → `git checkout --theirs uv.lock` → `uv lock` → `git add uv.lock`
- `dashboard/package-lock.json`：先解决 `dashboard/package.json` → `git checkout --theirs dashboard/package-lock.json` → `(cd dashboard && npm install --package-lock-only)` → `git add dashboard/package-lock.json`

### Playbook B：选择性 Cherry-Pick 单个上游 PR（不等发版抢修 Bug / 采纳特性）

```powershell
# 整单采纳（自动识别 1 父节点 squash 或 2 父节点 merge commit，附带 -x 溯源）
.\custom\scripts\cherry-pick-upstream-pr.ps1 -PrNumber 3217

# 部分采纳（自动排除高频冲突文件如 CHANGELOG.md / docs/，写入 Upstream-Commit 溯源尾注）
.\custom\scripts\cherry-pick-upstream-pr.ps1 -PrNumber 3217 -ExcludePaths @("CHANGELOG.md", "docs/")
```

---

## 6. CI 门禁与自动化巡检

- **`.github/workflows/fork-ci.yml`**（`pull_request` 与 `push` 到 `custom/main`）：
  - `upstream-budget`：非 `sync/*` PR 严禁修改 `custom/`、`.github/workflows/fork-*` 和白名单之外的任何上游文件，并在 Summary 中展示相对 `origin/main` 的累计漂移。
  - `sync-provenance`：`sync/upstream-*` 必须包含 `--no-ff` 合并提交；`sync/cherry-pick-*` / `sync/partial-*` 每个提交必须包含 `(cherry picked from commit ...)` 或 `Upstream-Commit:` 尾注。
  - `custom-backend`：执行 `uv sync --inexact` + `uv pip install -e ./custom/backend` + Ruff + `custom/backend/tests` + 上游扩展/DB 兼容测试 + **AGPL/GPL 许可证阻断扫描**（强制禁止 `pymupdf` / `fitz`）。
  - `custom-frontend`：执行 `npm ci` + `tsc --noEmit` + Vite 生产构建 + 产物品牌断言（校验 `ZERON 薪莫愁` 且不含 `<title>Octop</title>` 或 `#e85d75`）。
- **`.github/workflows/fork-upstream-watch.yml`**（每周一 UTC 02:00 / 北京时间 10:00 及手动触发）：
  - 只读对比 `TencentCloud/Octop` 最新 Release 与 `custom/main`，计算提交差量、DB 迁移差量及文件重叠清单，自动创建去重的 `[Upstream Sync]` 评估 Issue，绝不盲目自动合并。
- **上游工作流隔离**：`pinedu/Octop` 已通过 `gh workflow disable` 禁用 11 个上游发布/防灌水/桌面构建工作流，并设置仓库变量 `PR_AUTHOR_GUARD=off`，仅保留上游 `ci.yml` 与本 Fork 的 `fork-*.yml`。
