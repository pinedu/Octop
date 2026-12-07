# 工资数据监理月报

生成《工人工资数据监理服务月报》（项目端）整月报告，输出 Word（.docx）。结构与措辞以用户提供的标准月报成品为基准：封面信息表九行加数据来源声明，标题、指标名、字段名、措辞一律对齐标准件。

## 使用方法

1.1.0 平台优先调用 `qxb_monthly_report_facts`，下载响应的原始 `factsFile` 并校验 SHA-256，
再在预装依赖/字体的执行器中运行：

```sh
python skills/month-report-builder/scripts/build_full_report.py \
  --facts /work/facts.json --target 202609 --data /work --output /work/monthly.docx
```

事实包只接受已授权项目/指定月份，不通过替换未授权账号规避权限。可信双零表示尚未发放；
失败/部分/缺失保持待核验，历史未采集不造零。判定与图表完全离线运行，保留模板所有章节，
不会再拉考勤/工资接口或复用旧缓存。契约见 `skills/month-report-builder/references/facts-v1.md`。
输入下载地址不可作为最终报告链接，DOCX 需通过平台文件发布工具发布。

- 外部数据源仅黔薪保（qxb）MCP；超付与欠付板块联动工资判定引擎，按 JudgeConfig 配置口径，默认走预警值口径。
- 无数据源字段就地标【待填】，并汇总进《待补充数据清单》，不虚构数据。
- 判定引擎路径可用 `--engine` 指定，或先手动跑引擎再用 `QXB_ENGINE_JSON` 直载结果。

## 插件内容

技能指令：`skills/month-report-builder/SKILL.md`。

随附资源：

- `SKILL.md` — 技能主指令
- `scripts/`（2 个）— 可执行脚本：`build_full_report.py`、`datasources.py`
- `references/facts-v1.md` — MCP 原始事实输入契约

本插件只包含一个原生 Pi 技能，不包含 MCP 连接、JavaScript 扩展或闭源二进制。

## 运行要求与权限

- Python 3 与 shell 执行权限（`scripts/build_full_report.py`）。
- `python-docx`、`openpyxl`、`matplotlib`。
- 黔薪保（qxb）MCP 连接。

安装插件不会安装依赖、创建连接、开放网络或授予额外工具权限。

## 配置键

以下为技能脚本读取的环境变量，均为非密钥配置项，插件内不含任何密钥值：

- `QXB_CACHE_FILE`
- `QXB_ENGINE_JSON`
- `QXB_FAST_MODE`
- `QXB_SKIP_MATRIX`
- `MONTH_REPORT_FONT_PATH`：显式指定预装的中文字体（如 Noto Sans CJK）

## 限制与已知问题

1. 跨插件依赖：同时安装 `wage-pay-judge >= 1.1.0`，支持相邻 skills 与本仓库 plugins 两种布局。其他布局须把依赖脚本与生成器按相邻 skills 布置。
2. 极速模式默认开启（`QXB_FAST_MODE=1`）：考勤只拉报告年 1 月至报告月，报告年之前的月份不拉；只有显式设 `QXB_FAST_MODE=0` 才走全量历史。
3. 欠付第二轮必须跑：引擎历史窗口默认取报告年年初至报告月前，跨年不计；可用 `--history` 覆盖。
4. 缓存为单个文件（默认 `<data>/qxb_cache/qxb_cache.json`），写盘用临时文件加原子替换，不产生半截 JSON。

## 联动与依赖

- 依赖 `wage-pay-judge` 插件提供判定引擎与数据源。
- 仓库 `runtime/month-report/Dockerfile` 提供预装依赖/字体的镜像构建方案；执行器无需联网。

## 版本与署名

- 插件版本：`1.1.2`：离线事实输入、未知与可信零值分离、原模板与工资引擎复用、固定运行时方案；保留已核验进离场人数和当前合规快照时点。
- 来源：`pinedu/xmc-work-wiki`，commit `1804ea88a3b0546ec54eccfd54c0e2f9fcce3f56`，路径 `skills/month-report-builder/`。
- 初版从源仓库原样迁入；1.1.0 在保留署名与两轮判定规则的基础上升级。
- 许可：MIT（随附 `LICENSE`，版权归源仓库作者）。
