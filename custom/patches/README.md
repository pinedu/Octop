# 上游文件最小改动白名单政策（Last-Resort Upstream Patches）

**ZERON 薪莫愁** 坚持 **0-diff 上游原则**：优先使用 `octop.extensions`、Harness 插件、`custom/dashboard/` Vite 叠加层与 `custom/deploy/` 部署叠加层，**尽量保持上游文件零修改**。

## 准入规则

仅当以下条件 **全部满足** 时，才允许修改上游文件并将路径登记至 [`upstream-touch-allowlist.txt`](upstream-touch-allowlist.txt)：

1. 已验证无法通过 `octop.extensions`、Harness 插件、`custom/dashboard/overrides/` 或部署叠加层实现；
2. 改动控制在 **单个文件 1–5 行**（最小钩子），全局白名单总数严格控制在 **≤ 5 个文件**；
3. 在下方登记表中记录准确路径、改动原因、引入日期及对应的上游 Issue/PR 追踪链接（若上游已合入替代能力，须在下次同步后删除本白名单条目并还原该文件）。

## 当前已批准的上游触点清单

| 上游文件路径 | 改动行数 | 原因与不可替代说明 | 引入日期 | 上游追踪 / 退出计划 |
|---|---:|---|---|---|
| *（当前为空 — 0 个上游文件被修改）* | 0 | — | — | — |
