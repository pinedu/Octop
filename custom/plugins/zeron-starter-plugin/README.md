# ZERON 薪莫愁 Harness 示例插件 (`zeron-starter-plugin`)

本目录提供一个零侵入的 Octop Harness `kind: tool` 插件模板，用于为 **ZERON 薪莫愁** 的智能体快速扩展企业业务工具，无需修改上游 `src/octop/` 任何源码。

## 包含工具

- `zeron_workspace_info`：返回管理员配置的租户信息（企业名称、发薪周期、支持联系方式）及当前时间，演示 `config_fields` + `get_tool_config()` 用法。
- `zeron_payroll_checklist`：按指定账期（如 `2026-11`）和部门生成标准薪酬核算核对清单。

## 安装与启用

1. 使用 CLI 从本地目录安装（推荐在虚拟环境中使用 `--no-sync` 避免卸载自定义后端扩展）：

```bash
uv run --no-sync octop plugin install ./custom/plugins/zeron-starter-plugin
```

或直接使用环境内的 `octop` 命令：

```bash
octop plugin install ./custom/plugins/zeron-starter-plugin
```

2. 若服务已在运行，在控制台 **插件管理** 页面点击刷新，或调用热重载接口：

```bash
POST /api/plugins/reload
```

3. 在 **控制台 → 智能体 / 工具管理** 中为目标智能体启用 `zeron-starter-plugin`，并按需填写 `company_name`、`payroll_cycle`、`support_contact` 配置项。

## 二次开发扩展建议

- 复制本目录为新插件目录（例如 `custom/plugins/zeron-hr-connector/`），修改 `plugin.yaml` 中的 `id` 与元信息。
- 如需拦截 Agent 对话轮次（审计、合规脱敏、自定义上下文注入），将 `kind` 设为 `hook` 并在 `setup(ctx)` 中调用 `ctx.middleware(...)`。
- 如需下发企业标准作业指导书（SOP），将 `kind` 设为 `skill` 并调用 `ctx.skills("skills")`。
- 如需接入自研 IM 通道，将 `kind` 设为 `channel` 并调用 `ctx.channel(...)`。
