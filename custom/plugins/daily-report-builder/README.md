# 劳资日报生成

生成项目劳资日报 docx。采用 GB/T 9704 公文版式并自建 OOXML 骨架，不依赖任何 docx 模板：A4 页边距上 37、下 35、左 28、右 26 毫米，正文仿宋_GB2312 三号、固定行距 28pt、首行缩进 2 字，三级标题分别为黑体、楷体、仿宋，表格宋体 9pt 表头 D9D9D9 跨页重复，六项信号灯色块，页眉页脚按标准件设置；两处分页（封面后/结论后），正文无附件、不出现考勤覆盖率（2026-11-04 定稿）。

## 使用方法

- 触发词：日报、每日报告、劳资日报、生成日报。
- 数据取自黔薪保（qxb）MCP：六项制度状态、当日考勤、新增进场与离场退场、岗前教育（班组晨会）。
- 管理建议由引擎按当日数据实时生成，可用 `--advice` 人工覆盖。

## 插件内容

技能指令：`skills/daily-report-builder/SKILL.md`。

随附文件（共 3 个）：

- `SKILL.md` — 技能主指令
- `scripts/`（2 个）— 可执行脚本：`build_daily_report.py`、`gb_layout.py`

本插件只包含一个原生 Pi 技能，不包含 MCP 连接、JavaScript 扩展或闭源二进制。

## 运行要求与权限

- Python 3 与 shell 执行权限（`scripts/build_daily_report.py`、`scripts/gb_layout.py`）。
- 黔薪保（qxb）MCP 连接，用于取六项制度、考勤与进退场数据。

安装插件不会安装依赖、创建连接、开放网络或授予额外工具权限。

## 限制与已知问题

1. 跨插件依赖（重要）：`scripts/build_daily_report.py` 按固定路径 `~/.workbuddy/skills/wage-pay-judge/scripts` 加载数据源 `datasource_qxb.py`，这是源仓库遗留的机器私有路径。未把 `wage-pay-judge` 装在该位置时取数直接失败，需改脚本里的路径常量或建立目录映射。
2. 因此本插件实际需要同时安装 `wage-pay-judge`，且安装位置要匹配上述路径。

## 联动与依赖

- 数据源复用 `wage-pay-judge` 插件。

## 版本与署名

- 插件版本：`1.0.2`（取自 `SKILL.md` frontmatter）。
- 来源：`pinedu/xmc-work-wiki`，commit `3f19d84e2c53329e83d9ff2c88b7fb45d8fcad17`，路径 `skills/daily-report-builder/`。
- 迁移方式：随源仓库 1.0.2 同步迁入。1.0.2 = 1.0.1（项目编号动态解析、移除内置真实编号）+ 2026-11-04 结构定稿（取消附件表4、取消考勤覆盖率、两处分页），并修正 `gb_layout.py` 过期分页注释。
- 许可：MIT（随附 `LICENSE`，版权归源仓库作者）。
