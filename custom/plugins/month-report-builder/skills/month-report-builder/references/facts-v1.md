# 月报事实输入 v1

事实包由 `qxb_monthly_report_facts` 输出，承载已经按当前用户项目范围授权、按报告月过滤、
按 API 可靠总数验证数据库覆盖度后的数据。插件不持有令牌、不再次请求 API。

```json
{
  "schemaVersion": 1,
  "projectId": "authorized-project-id",
  "month": "2026-09",
  "generatedAt": "2026-11-10T05:00:00Z",
  "project": {"name": "示例项目"},
  "meta": {"建设单位": "已核验的单位名称"},
  "history": {"status": "not_requested", "reason": "本次只采集报告月，历史未完整采集"},
  "datasets": {
    "roster": {"status": "complete", "source": "database", "items": []},
    "salary": {"202609": {
      "status": "complete", "source": "database", "apiTotal": 0, "dbCount": 0,
      "totalCount": 0, "items": []
    }},
    "attendance": {"202609": {
      "status": "complete", "source": "database", "apiTotal": 20, "dbCount": 20,
      "totalCount": 20,
      "items": [{"personId": "p1", "name": "示例人员", "team": "木工班", "days": 20}],
      "byIdDays": {"p1": 20}, "byNameDays": {"示例人员": 20}
    }},
    "payrolls": {"202609": {
      "status": "complete", "source": "database", "totalCount": 0, "sum": "0.00", "items": []
    }}
  }
}
```

`schemaVersion=1`、`projectId`、`month` 必填；月份支持 `YYYY-MM`/`YYYYMM`。
调用时传 `--project-id` 则必须与 facts 一致；`--target` 必须与报告月份一致。
所有集合只有 `status=complete` 才参与计算；缺省/partial/unknown/error 都表示缺失。
除工资批次允许仅带 `sum` 与 `totalCount` 外，可信集合必须显式带 `items`，省略不能等同空集。
`source/apiTotal/dbCount/coverage` 等来源元信息原样保留在结构化结果中，不能让模型推断覆盖度。
数据库唯一记录数不少于 API 可靠总数可以视为数量覆盖；此校验由 MCP 服务负责，不代表逐条内容完全相同。

最小字段：

| 数据集 | items 字段与口径 |
| --- | --- |
| roster | `personId,name,team,gong,contract,status,entry,labor`；缺字段保留空，不伪造签约状态 |
| salary[YYYYMM] | `personId,name,team,pay,rows?,payWay?`，每人聚合实发；pay 为元，允许十进制字符串；缺金额拒绝 |
| attendance[YYYYMM] | `personId,name,team,days`，每人每班组已按日期去重的月出勤天数，禁止逐条打卡代替天数 |
| payrolls[YYYYMM] | `finalPay` 元，或者集合级 `sum` 元和 `totalCount` 批次数 |

跨班组必须提供 `byIdDays` 与无重名歧义时的 `byNameDays`，值是日期并集天数，不可将班组天数相加。
相同 personId 多姓名拒绝合并。相同姓名/班组存在多个人时须先明确身份，不能自动相加。
工资明细与工资批次均可信为 0，等价“尚未发放”；任一未取到/失败不是零。
工资有值时须与批次金额对平；缺失或不平的工资异常结论为待核验。

历史月份按相同结构添加；未提供的月份不造零。`history.status!=complete` 会在报告清单提示历史覆盖不足。
可选 `priceTable:{工种:[low,high]}`；缺省使用 skill 自带市场行情参考，仍由原判定引擎执行两轮法。
`meta` 用模板已有中文字段名，`compliance` 按 qxb 合规快照 `{indicators:{...}}` 原有契约。
可选集合：`complaints/fundFlow/outputValue/inspections/yearlySalary` 是普通 envelope；
`offlineAttendance/sixIndicators/entryExit` 是按月 envelope，字段沿用既有 DataSource 契约。
未提供这些集合时就地待填，尤其投诉失败不能写“0起”。
