# 工资超欠付判定

判定工人工资是否超付或欠付。上传或指定当月工人工资册与考勤后，计算工人日薪（当月实发除以当月考勤），与工种市场单价区间比对：日薪高于工种上限的 1.30 倍判超付；低于下限的 0.85 倍判可能欠付并进入第二轮，用该工人全部工作历史的平均日薪再比对工种下限，仍低于下限即坐实欠付。

## 使用方法

1.1.0 新增 `--facts /work/facts.json` 离线模式，接收 `qxb_monthly_report_facts` 原始事实包，
继续复用原两轮法；不再读取凭据、逐页取数或重采历史。来源缺失与取数成功为零分开处理，
仅工资明细与工资批次均完整可信且均为零，才表示“该月尚未发放”。
`facts_status` 返回数据来源/覆盖信息、缺项与 `auditStatus`；pending 时不能形成最终异常结论。

- 适用于建设单位或甲方对农民工工资合规做批量核查。
- `scripts/judge.py` 为判定引擎，`scripts/datasources.py` 为数据源桥接，`scripts/datasource_qxb.py` 实现黔薪保 MCP 数据源，`scripts/scan_attachments.py` 用于附件扫描提取。
- 判定口径通过 `scripts/judge_config.sample.json` 的配置结构给出，示例仅供参考。

## 插件内容

技能指令：`skills/wage-pay-judge/SKILL.md`。

随附资源：

- `SKILL.md` — 技能主指令
- `references/`（2 个）— 参考规则、案例与模板文档：`工种别名映射.md`、`工种单价预估范围.md`
- `scripts/`（5 个）— 可执行脚本：`datasource_qxb.py`、`datasources.py`、`judge.py`、`judge_config.sample.json`、`scan_attachments.py`
- `scripts/datasource_facts.py` — 经过 MCP 授权和覆盖验证的事实包离线适配器

本插件只包含一个原生 Pi 技能，不包含 MCP 连接、JavaScript 扩展或闭源二进制。

## 运行要求与权限

- Python 3 与 shell 执行权限。
- `openpyxl`，用于读取工资册 xlsx。
- 黔薪保（qxb）MCP 连接，用于拉取考勤与工资数据。

安装插件不会安装依赖、创建连接、开放网络或授予额外工具权限。

## 配置键

以下为技能脚本读取的环境变量，均为非密钥配置项，插件内不含任何密钥值：

- `QXB_CACHE_FILE`
- `QXB_CALL_INTERVAL`
- `QXB_PROJECT_ID`
- `QXB_SKIP_MATRIX`

## 限制与已知问题

1. `SKILL.md` 的 frontmatter 未声明 `version` 字段（源仓库自身约定要求声明），迁移时保留原样，插件版本按 1.0.0 发布。
2. 引擎以子进程方式被生成器调用时存在偶发瞬崩（同命令手动重放可成功，根因未明），可用 `QXB_ENGINE_JSON` 预生成结果直载绕开。
3. 工种单价数据来自 `references/工种单价预估范围.md`，超出该表覆盖范围的工种不参与判定。
4. 判定结果依赖考勤与工资册原始数据准确性，源数据缺失时须标缺项而非补值。

## 联动与依赖

- 被 `month-report-builder` 与 `daily-report-builder` 复用数据源与判定引擎，这两个插件需同时安装。

## 版本与署名

- 插件版本：`1.1.2`：新增事实包离线适配，同名同班组按人员ID区分，未知对账不输出零值比较；原两轮阈值与判定公式保持一致。
- 来源：`pinedu/xmc-work-wiki`，commit `1804ea88a3b0546ec54eccfd54c0e2f9fcce3f56`，路径 `skills/wage-pay-judge/`。
- 初版从源仓库原样迁入；1.1.0 增加离线适配并保留原署名与许可。
- 许可：MIT（随附 `LICENSE`，版权归源仓库作者）。
