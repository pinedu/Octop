# ZERON 薪莫愁 — 项目管理与运维规范手册

本手册适用于 **ZERON 薪莫愁** 企业业务平台（中心服务端 + 轻量桌面客户端 C/S 架构）的日常部署、运维、备份与版本交付。

---

## 1. 交付架构与安全基线

- **中心服务端（Linux + Docker Compose）**：
  - `zeron-xmc-app`：FastAPI + React SPA（ZERON 薪莫愁定制叠加层 + `zeron-xmc-ext` 扩展，AGPL-free，内置 `local-embedding` 与预烘培中文向量模型 `BAAI/bge-small-zh-v1.5`）。
  - `zeron-xmc-pg`：独立 PostgreSQL 16 + `pgvector` 容器，**仅运行于 Docker 内部桥接网络 `zeron-xmc-net`，不向宿主机或局域网暴露 5432 端口**。
- **平台安全与权限基线（默认强制开启）**：
  - `ZERON_XMC_DISABLE_SETUP_WIZARD=true`：彻底关闭 `/setup` 与数据库/模型初始化向导，打开平台直达 `/login`。
  - `ZERON_XMC_STRICT_MODEL_ACCESS=true`：模型能力默认拒绝，普通用户无法访问 `/api/providers`，仅可使用管理员在「管理 → 模型授权」中按**单个用户**或**用户分组**动态分配的模型。
  - `ZERON_XMC_MINIMAL_USER_PERMISSIONS=true`：普通用户默认仅拥有「对话 / 专家 / 知识库 / 连接器」四项核心业务能力，其余能力由管理员按需授权。
  - `ZERON_XMC_AUTO_ENABLE_KNOWLEDGE=true`：内置知识库开箱即用，启动时自动挂载预置向量模型、确保 PostgreSQL `vector` 扩展并自动启用知识库，无需管理员或用户手动安装依赖/下载模型。
  - `ZERON_XMC_DISABLE_SELF_UPDATE=true`：禁止通过上游 PyPI 在线覆盖升级。
- **桌面客户端（Windows Electron 轻量 C/S 模式 + 自动更新）**：
  - 不打包本地 Python 运行时、不创建本地 SQLite 数据库、无初始化向导。
  - 启动直连中心服务端 `/login`，并支持在侧栏左下角菜单或系统托盘切换服务端地址。
  - **自动更新机制**：在生产服务器 `/opt/zeron-xmc/config/.env` 中配置只读 Fine-Grained GitHub PAT（仅授权 `pinedu/Octop` 的 `Contents: Read-only`）到 `ZERON_XMC_DESKTOP_GITHUB_TOKEN` 后，中心服务端通过 `/api/ext/desktop/releases/latest` 与 `/api/ext/desktop/releases/download/{tag}/{filename}` 自动代理并落盘缓存私有仓库 `fork-v*` Releases 的 `.exe`（按 `SHA256SUMS.txt` 强制校验）；桌面客户端（`remote` 与 `local`）后台静默下载校验完成后，自动提示「重启并更新」并调用 NSIS `/S --updated --force-run` 静默覆盖自启。

---

## 2. 服务器标准目录结构（`/opt/zeron-xmc`）

```text
/opt/zeron-xmc/
├── src/                          # 源码发布目录（由本地 deploy-server.ps1 同步）
├── compose/
│   └── docker-compose.prod.yml   # 生产编排文件
├── config/
│   ├── .env                      # 生产环境密钥与配置（权限 600，严禁入库）
│   └── .env.example              # 配置模板
├── data/
│   ├── pg/                       # PostgreSQL 持久化数据目录
│   └── octop/                    # 平台文件卷（Agent 工作空间/头像/上传文件/日志）
├── backups/                      # 定时备份目录（SQL.gz + data tar.gz + sha256，保留 14 天）
├── logs/
│   ├── releases.log              # 发布与回滚审计记录
│   └── backup.log                # 定时备份日志
├── scripts/
│   ├── deploy.sh                 # 构建新镜像、滚动发布并执行健康与安全校验
│   ├── rollback.sh               # 一键回滚至上一版本（previous 或指定 rel-* 标签）
│   ├── status.sh                 # 一键状态、健康、DB 与备份巡检
│   ├── backup.sh                 # 在线全量备份（每日 03:00 cron 自动执行）
│   ├── restore-db.sh             # 数据库恢复脚本
│   └── logs.sh                   # 查看实时日志
└── OPS_RUNBOOK.md                # 本运维手册
```

---

## 3. 日常运维命令速查

### 3.1 服务器端运维命令

```bash
# 查看全栈运行状态、健康接口、安全策略与最近备份
/opt/zeron-xmc/scripts/status.sh

# 查看实时日志（默认 app，可选 pg）
/opt/zeron-xmc/scripts/logs.sh app 200
/opt/zeron-xmc/scripts/logs.sh pg 100

# 立即执行一次在线备份（数据库 + 数据卷 + SHA-256）
/opt/zeron-xmc/scripts/backup.sh

# 回滚到上一个发布版本（秒级切换）
/opt/zeron-xmc/scripts/rollback.sh previous

# 从备份恢复数据库（会先暂停 app 容器）
/opt/zeron-xmc/scripts/restore-db.sh /opt/zeron-xmc/backups/zeron-db-YYYYMMDD-HHMMSS.sql.gz --yes
```

### 3.2 本地一键发布服务端 + 打包桌面端

```powershell
# 1. 一键同步代码并发布到中心服务器（走 SSH 密钥，无明文密码）
.\custom\scripts\deploy-server.ps1 -ServerHost 10.0.1.9 -User dusong -Port 8098

# 2. 本地打包 Windows 轻量企业桌面客户端（预置直连服务端地址）
.\custom\scripts\build-desktop-win.ps1 -ServerUrl "http://10.0.1.9:8098"

# 3. 如需打包并立即在本机静默安装：
.\custom\scripts\build-desktop-win.ps1 -ServerUrl "http://10.0.1.9:8098" -Install
```

---

## 4. 管理员业务初始化与运营流程

1. **首次登录与改密**：
   - 访问平台登录页，使用运维在 `/opt/zeron-xmc/config/.env` 中预置的初始管理员账号登录。
   - **安全要求**：首次登录后立即通过右上角头像菜单 →「修改密码」更换为正式强密码。
2. **统一配置模型供应商**：
   - 进入「**管理 → 模型**」（`/admin/models`），添加企业采购的模型供应商与 API Key，并启用所需对话模型（普通用户全程不可见）。
3. **创建用户与用户分组**：
   - 进入「**管理 → 用户**」（`/admin/users`），新建普通员工账号或按部门建立用户分组（新普通用户默认仅拥有「对话 / 专家 / 知识库 / 连接器」权限）。
4. **动态分配与收回模型权限**：
   - 进入「**管理 → 模型授权**」（`/admin/model-grants`），可按**单个用户**（含批量分配/批量收回）或**用户分组**勾选可用模型。
   - 保存后**立即生效**；收回权限或停用分组后，对应普通用户将立即停止使用该模型。

---

## 5. 版本管理与变更规范

1. **生产同步交付铁律**：每次代码改动验证通过后，**必须立即同步发布至中心生产服务器**（当前内网互通地址 `http://10.0.1.9:8098`，后续统一做外网域名映射供 C 端用户访问），且运行端口与最新 Windows 桌面端安装包均**基于生产服务器构建与运行**（使用 `.\custom\scripts\deploy-server.ps1 -ServerHost 10.0.1.9 -User dusong -Port 8098 -BuildDesktop -InstallDesktop`；接入外网域名后传入 `-DesktopServerUrl "https://<外网域名>"`）。
2. **零改上游原则**：所有二开改动严格留在 `custom/` 目录，发布前须确认 `git diff --name-only origin/main` 对上游目录为 **0-diff**。
3. **发布前门禁**：每次发版前本地执行 `ruff check`、`pytest custom/backend/tests`、`tsc --noEmit`。
4. **镜像保留策略**：`deploy.sh` 自动将当前运行版本标记为 `previous` 并保留最近 5 个 `rel-*` 发布标签，确保任何异常可在 30 秒内完成回滚。
5. **密钥与备份安全**：`/opt/zeron-xmc/config/.env` 与 `/opt/zeron-xmc/backups/*` 必须保持 `600` 权限，严禁将任何密码或 API Key 提交至代码仓库。
