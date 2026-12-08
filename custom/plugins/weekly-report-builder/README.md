# 劳资周报生成

每周一早上对上一个完整自然周做「用工量 + 人工费预估」快报。数据取自黔薪保平台（qxb MCP，复用 wage-pay-judge 数据源），按「工种行情区间中价 × 去重考勤天数」估算上周人工费与本月已累计人工费。输出四件套：Word 周报（GB/T 9704 公文版式）+《工种人数清单》Excel 附件 + 结构化 JSON + 可直接发送的消息文本。

## 使用方法

- 触发词：周报、每周报告、劳资周报、人工费预估、用工人数周报、weekly report。
- 报告周 = 运行日所在 ISO 周的上一个完整自然周（周一 00:00:00 ~ 周日 23:59:59），可用 `--week` 显式指定。
- 预估单价 = （工种下限 + 工种上限）÷ 2，口径与 month-report-builder / wage-pay-judge 一致。
- 两阶段运行：`--json` 取数渲染一条命令直出四个文件；`--fill-from` 复用 JSON 零 MCP 重出。

```bash
python scripts/build_weekly_report.py \
    --data "<工作空间>" \
    --json "<工作空间>/周报数据.json"
```

## 插件内容

技能指令：`skills/weekly-report-builder/SKILL.md`。

随附文件（共 5 个）：

- `SKILL.md` — 技能主指令
- `scripts/`（2 个）— `build_weekly_report.py`（主脚本）、`report_config.json`（项目配置模板，不含 project_id）
- `references/`（2 个）— `工种单价预估范围.md`（88 工种行情区间）、`工种别名映射.md`（工种名归一）

本插件只包含一个原生 Pi 技能，不包含 MCP 连接、JavaScript 扩展或闭源二进制。

## 运行要求与权限

- Python 3 与 shell 执行权限；Excel 附件依赖 openpyxl，Word 版式为自建 OOXML 骨架，不需要 python-docx / docx 模板。
- 黔薪保（qxb）MCP 连接：打卡流水、花名册、人员档案、项目元数据。
- qxb MCP 串行铁律：所有调用自动串行、间隔 5 秒，严禁并发（继承自数据源）。

安装插件不会安装依赖、创建连接、开放网络或授予额外工具权限。

## 联动与依赖

- **跨插件依赖（重要）**：本 skill 不复制代码，通过 `sys.path` 桥接加载兄弟插件的模块：
  - `wage-pay-judge/scripts/datasource_qxb.py`（QxbMcpDataSource 数据源与班组→工种反推）
  - `daily-report-builder/scripts/gb_layout.py`（GB/T 9704 版式）与 `build_daily_report.py`（劳务判据 / 花名册原始行 / 封面折行）
- 因此需与 `wage-pay-judge`、`daily-report-builder` 安装在同一技能根目录下，二者一行不改。
- 参考文件（`references/`）从 `wage-pay-judge/references/` 原样复刻，属市场基准、非项目数据，可随 skill 分发。

## 限制与已知问题

1. 默认在当前会话交付消息文本与附件；若用户明确要求且已配置企业微信通道，可由会话侧按需同步发往企业微信，脚本不直接调 IM CLI。
2. 每周一 09:00 的定时执行不在 skill 内固化，由会话侧按需创建自动化任务。
3. 金额均为行情单价粗估，仅用于资金体量参考，不作结算依据（周报内已注明）。
4. 本地预览独占锁：docx/xlsx 被预览程序打开时自动改出 `_修订` 副本并告警，关闭预览后重跑即可写回原名。
5. 平台在岗快照（onJobNum）仅作交叉校验，不进周报主数字。

## 版本与署名

- 插件版本：`1.0.0`（首版）。
- 来源：`weekly-report-builder.zip`（2026-11-10 定稿），计算口径经用户逐条拍板。
- 许可：MIT（随附 `LICENSE`）。
