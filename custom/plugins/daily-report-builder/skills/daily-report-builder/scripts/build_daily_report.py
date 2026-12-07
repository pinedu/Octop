#!/usr/bin/env python3
"""日报生成引擎（daily-report-builder）

GB/T 9704 公文版式劳资日报。版式由 gb_layout.py 直接生成 OOXML 全部部件
（document/styles/settings/fontTable/页眉页脚），不依赖任何 docx 模板：
A4 页边距上37下35左28右26mm、正文仿宋_GB2312 三号/固定行距28pt/首行缩进2字、
一级黑体不加粗/二级楷体加粗/三级仿宋加粗、表格宋体9pt（密集8.5pt）表头D9D9D9
跨页重复、六项信号灯色块、页眉宋体小五加下划线、页脚页码+右侧数据支持、首页不同。

数据层直接复用 wage-pay-judge 的 datasource_qxb.py（QxbMcpDataSource），
不复制代码，连接与串行铁律（每次 MCP 调用间隔 5 秒）随源文件继承。

两阶段用法（管理建议缺省由引擎按当日数据自动生成，--advice 可人工覆盖；
--fill-from 复用首轮 JSON，零 MCP 调用）：
  阶段1  python build_daily_report.py --json out.json --out 日报.docx
  阶段2  python build_daily_report.py --fill-from out.json --out 日报.docx
"""

import argparse
import contextlib
import datetime as _dt
import json
import os
import re
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _resolve_sibling_scripts(skill_slug: str, marker_file: str) -> str:
    """Resolve sibling skill scripts across workspace skills/, repo plugins/, and legacy ~/.workbuddy."""
    candidates = [
        os.path.normpath(os.path.join(SKILL_DIR, "..", skill_slug, "scripts")),
        os.path.normpath(
            os.path.join(SKILL_DIR, "..", "..", "..", skill_slug, "skills", skill_slug, "scripts")
        ),
        os.path.join(os.path.expanduser("~"), ".workbuddy", "skills", skill_slug, "scripts"),
    ]
    for path in candidates:
        if os.path.isfile(os.path.join(path, marker_file)):
            return path
    return candidates[0]


WAGE_SCRIPTS = _resolve_sibling_scripts("wage-pay-judge", "datasource_qxb.py")

DEFAULT_CONFIG = {
    "project_name": "",          # qxb 项目名（单项目账号可空，运行时自动选用）
    "项目编号": "",              # 动态取值（--project-code > config > 平台项目信息）；禁止内置具体编号
    "劳资专管员": "",
    "公司名称": "贵州薪莫愁数据有限公司",
    "输出目录": ""                # 缺省=当前工作目录
}

# 花名册原始行的进/离场日期候选键（平台字段名未固化，多候选归一）
ENTRY_KEYS = ("entryDate", "hireDate", "beginDate", "inDate")
LEAVE_KEYS = ("endDate", "leaveDate", "quitDate", "outDate", "exitDate", "dismissDate")
# 项目编号属于具体项目，不属于 Skill：平台项目信息中文字段优先、英文键兼容（字段名未固化，待实测收敛）
PROJECT_CODE_KEYS = ("项目编号", "projectCode", "projectNo")


def resolve_project_code(meta, cfg, cli_code=""):
    """项目编号动态解析：CLI 显式 > config 显式 > 平台项目信息 > 空串。
    Skill 内不得内置或沿用任何真实项目编号；取不到时封面显示「—」，不臆造。"""
    for v in (cli_code, (cfg or {}).get("项目编号")):
        s = str(v or "").strip()
        if s:
            return s
    for k in PROJECT_CODE_KEYS:
        s = str((meta or {}).get(k) or "").strip()
        if s:
            return s
    return ""


def load_config(path):
    cfg = dict(DEFAULT_CONFIG)
    if path and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception as e:
            print(f"[warn] 配置 {path} 读取失败（{e}），用默认配置", file=sys.stderr)
    return cfg


def _d8(v):
    """任意日期字符串 → YYYYMMDD 8 位数字（取前 8 位），无效返回空。"""
    digits = re.sub(r"\D", "", str(v or ""))
    return digits[:8] if len(digits) >= 8 else ""


def parse_date(s):
    s = (s or "today").strip()
    if s.lower() in ("today", ""):
        return _dt.date.today()
    digits = re.sub(r"\D", "", s)
    if len(digits) == 8:
        return _dt.date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
    raise SystemExit(f"[error] 无法解析日期：{s}（用 YYYYMMDD / YYYY-MM-DD / today）")


# ----------------------------- 数据抓取 -----------------------------

def get_datasource(cfg, project_name, project_id):
    """复用 wage-pay-judge 的 qxb 数据源（含 ~/.workbuddy/mcp.json 连接与串行铁律）。"""
    if not os.path.isdir(WAGE_SCRIPTS):
        raise SystemExit(f"[error] 找不到 wage-pay-judge 数据源目录：{WAGE_SCRIPTS}")
    if WAGE_SCRIPTS not in sys.path:
        sys.path.insert(0, WAGE_SCRIPTS)
    from datasource_qxb import QxbMcpDataSource  # noqa: E402
    qcfg = {"project_name": project_name or cfg.get("project_name") or ""}
    if project_id:
        qcfg["project_id"] = project_id
    # data 参数仅用于单价表定位，日报用不到，传空串即可
    return QxbMcpDataSource("", qcfg)


def fetch_day_attendance(ds, day, labour_type):
    """当日打卡流水 → 当日考勤人员（姓名×班组去重，仅劳务人员）。
    labour_type: {姓名: type码}；type 非空且 !='03'（01=管理等）→ 排除不统计，
    花名册查不到的人默认保留。返回 (on_site, leave_marked, excluded)。"""
    items = ds._items("qxb_attendance_records_list",
                      {"projectId": ds.project_id,
                       "begin": f"{day} 00:00:00", "end": f"{day} 23:59:59"},
                      label=f"attendance {day}")
    on_site, leave_marked, excluded = [], [], []
    seen = set()
    for it in items:
        raw = str(it.get("personName") or "").strip()
        if not raw:
            continue
        m = re.match(r"^(.*?)\s*[（(]\s*离场\s*[)）]\s*$", raw)
        name, is_leave = (m.group(1).strip(), True) if m else (raw, False)
        if not name:
            continue
        team = str(it.get("teamName") or "").strip()
        key = (name, team)
        if key in seen:
            continue
        seen.add(key)
        if labour_type.get(name, "03") != "03":
            excluded.append({"name": name, "team": team})
            continue
        rec = {"name": name, "team": team}
        on_site.append(rec)
        if is_leave:
            leave_marked.append(rec)
    return on_site, leave_marked, excluded


def fetch_roster_raw(ds):
    """花名册原始行：workers_list 单次试探（该端点在本账号有 zod 校验故障：
    list.0.state 返回数字非字符串，_items 的逐页重试会形成重试风暴——
    2026-11-03 实测，严禁对它用 _items），空/故障立即回退 contract_persons_list。"""
    rows = []
    try:
        r = ds._opt("qxb_workers_list", {"projectId": ds.project_id,
                                         "pageNum": 1, "pageSize": ds.page_size})
        if r:
            rows = r.get("items") or r.get("list") or []
    except Exception:
        rows = []
    if not rows:
        rows = ds._items("qxb_contract_persons_list", {"projectId": ds.project_id},
                         label="contract_persons")
    return rows or []


def fetch_entry_exit(ds, day):
    """当日新增/离场（2026-11-04 平台新工具，主口径）：
    qxb_entry_workers_list（state=1，区间入职且当前在职）+
    qxb_exit_workers_list（state=-1，区间离职，endDate=离职时间），
    beginDate=endDate=当日。仅留 type=03 劳务（与考勤口径一致）。
    接口失败返回 (None, None)（消费方回退花名册日期比对口径）。"""
    d = day.strftime("%Y-%m-%d")

    def _pull(tool):
        """单次探测式拉取（_opt，无重试）：entry/exit 接口对部分历史日期
        （如 2026-09-01）上游会持续报"响应结构不符合预期"，带重试的
        _items 会无限重试拖死进程。当日名单量小，单页足够；hasMore 时
        最多补拉 2 页。失败返回 None（消费方回退花名册口径）。"""
        out = []
        for page in (1, 2, 3):
            r = ds._opt(tool, {"projectId": ds.project_id,
                               "beginDate": d, "endDate": d,
                               "pageNum": page, "pageSize": 200})
            if r is None:
                return None if page == 1 else out
            items = r.get("items") or []
            for w in items:
                name = str(w.get("name") or "").strip()
                if not name:
                    continue
                t = str(w.get("type") or "").strip()
                if t and t != "03":
                    continue
                out.append({"name": name,
                            "team": str(w.get("teamName") or "").strip(),
                            "ent": str(w.get("entName") or "").strip()})
            if not r.get("hasMore"):
                break
        return out

    try:
        added = _pull("qxb_entry_workers_list")
    except Exception as e:
        print(f"[warn] entry_workers_list 失败（{e}），回退花名册口径", file=sys.stderr)
        added = None
    try:
        left = _pull("qxb_exit_workers_list")
    except Exception as e:
        print(f"[warn] exit_workers_list 失败（{e}），回退花名册口径", file=sys.stderr)
        left = None
    return added, left


def roster_changes(ds, day, rows=None):
    """当日新增 = 进场日期==当天；当日离场 = 离场日期字段==当天。
    rows 可传入已拉取的花名册原始行（避免重复拉取）。返回 (added, left, roster_size)。"""
    d8 = day.strftime("%Y%m%d")
    added, left = [], []
    if rows is None:
        rows = fetch_roster_raw(ds)
    for w in rows:
        name = str(w.get("name") or w.get("personName") or "").strip()
        if not name:
            continue
        team = str(w.get("teamName") or "").strip()
        entry = next((_d8(w.get(k)) for k in ENTRY_KEYS if _d8(w.get(k))), "")
        leave = next((_d8(w.get(k)) for k in LEAVE_KEYS if _d8(w.get(k))), "")
        if entry == d8:
            added.append({"name": name, "team": team, "src": "花名册进场日期"})
        if leave == d8:
            left.append({"name": name, "team": team, "src": "花名册离场日期"})
    return added, left, len(rows)


def fetch_six_status(ds):
    """六项制度官方状态（六个百分百指标）：qxb_project_compliance_get，月报同源。
    平台 rawStatus"是"→显示"已达标"、"否"→"未达标"，其余原文（预警/限期整改…）。
    失败返回 None（消费方降级：日报该块不插表，JSON 标注待核实）。"""
    comp = ds.compliance()
    if not comp:
        return None
    disp = {"是": "已达标", "达标": "已达标", "否": "未达标"}
    out = []
    for label, info in (comp.get("indicators") or {}).items():
        raw = str(info.get("raw") or info.get("status") or "待平台回填").strip()
        note_raw = str(info.get("note") or "").strip()
        out.append({"name": label,
                    "status": disp.get(raw, raw),
                    "raw": raw,
                    "note": _fmt_note(note_raw),
                    "note_raw": note_raw})
    return out


def _fmt_note(s):
    """平台回填原因的展示格式化：把“202609月”这类年月份粘连补成“2026年09月”，
    不改动语义（原文另存 note_raw 备查）。"""
    s = s or ""
    # 粘连形式 202609月 → 2026年9月
    s = re.sub(r"(\d{4})(\d{2})月",
               lambda m: f"{m.group(1)}年{int(m.group(2))}月", s)
    # 已带年、月份补零 2026年09月 → 2026年9月
    s = re.sub(r"(\d{4})年0(\d)月", r"\1年\2月", s)
    return s


def fetch_pre_education(ds, day):
    """当日岗前教育（班组晨会）：qxb_pre_job_education_list（2026-11-04 新工具）。
    按班组去重归并，汇总识别到的人员名单。无记录返回 []；接口失败返回 None。"""
    d = day.strftime("%Y-%m-%d")
    try:
        items = ds._items("qxb_pre_job_education_list",
                          {"projectId": ds.project_id,
                           "beginDate": d, "endDate": d},
                          label=f"pre_education {d}")
    except Exception as e:
        print(f"[warn] pre_job_education_list 失败（{e}），岗前教育留待核实", file=sys.stderr)
        return None
    teams = {}
    for it in items or []:
        team = str(it.get("teamName") or "").strip() or "未命名班组"
        rec = teams.setdefault(team, {"team": team, "people": [], "face_count": 0})
        with contextlib.suppress(ValueError, TypeError):
            rec["face_count"] += int(it.get("faceCount") or 0)
        det = it.get("detail") or {}
        person = str(det.get("workerName") or "").strip()
        if person:
            rec["people"].append(person)
    out = list(teams.values())
    for r in out:
        r["people"] = sorted(set(r["people"]))
    return out


def status_kind(status):
    """状态 → (类别, 底色, 字色)。正常=绿，预警/限期整改=橙黄，不达标/严重违规=红。"""
    s = str(status or "")
    if any(k in s for k in ("预警", "限期整改", "待完善")):
        return "FFEB9C", "9C6500"
    if any(k in s for k in ("否", "不达标", "严重违规", "未落实", "未缴纳", "未签订")):
        return "FFC7CE", "9C0006"
    return "C6EFCE", "006100"


def _names_cn(recs):
    return "、".join(
        (r["name"] + (f"（{r['team']}）" if r.get("team") else "")) for r in recs)


def _team_summary(recs):
    """人员名单的紧凑表述：≤5 人列名，超过 5 人按班组汇总（正式报告不在建议里铺长名单）。"""
    if not recs:
        return "无"
    if len(recs) <= 5:
        return _names_cn(recs)
    cnt = {}
    for r in recs:
        t = r.get("team") or "未分组"
        cnt[t] = cnt.get(t, 0) + 1
    return "、".join(f"{t}{n}人" for t, n in
                     sorted(cnt.items(), key=lambda x: (-x[1], x[0])))


def auto_advice(summary):
    """根据当日数据实时生成管理建议（编号分句、分号分隔）。
    规则：①六项非达标项逐条点因+整改建议；②在岗人数+新增/离场动态
    （新增→实名制登记/合同/考勤提示，离场→结算+花名册更新提示）；
    ③专户一致性常规关注。--advice 传入时人工建议优先生效。"""
    six = summary.get("六项状态") or []
    att = summary.get("考勤", {}) or {}
    added = (summary.get("新增", {}) or {}).get("detail") or []
    left = (summary.get("离场", {}) or {}).get("detail") or []
    items = []
    bad = [r for r in six if status_kind(r["status"])[0] != OK_FILL]
    if bad:
        for r in bad:
            reason = r.get("note") or "待核实"
            items.append(f"{r['name']}为{r['status']}：{reason}，"
                         f"建议核查该问题并督促责任方限期整改")
    elif six:
        items.append("六项制度状态全部达标，建议保持现有管理力度")
    else:
        items.append("六项制度状态待核实")
    line = f"当日劳务人员在岗{att['count']}人" if att.get('count') is not None else "当日劳务人员考勤待核实"
    if added:
        line += (f"，新增进场{len(added)}人（{_team_summary(added)}），"
                 "请及时完善实名制登记、劳动合同签订与考勤录入")
    elif summary.get("新增") is not None:
        line += "，当日无新增进场人员"
    else:
        line += "，新增进场情况待核实"
    if left:
        line += (f"，离场{len(left)}人（{_team_summary(left)}），"
                 "请及时办理离场结算并同步更新花名册")
    elif summary.get("离场") is not None:
        line += "，当日无离场人员"
    else:
        line += "，离场情况待核实"
    items.append(line + "。")
    items.append("持续跟踪工资专户进账、拨付与考勤的一致性")
    # 单条内部不以句号收尾，条目间用分号，整段末尾才落句号（避免出现“。；”）
    items = [t.rstrip("。；;，,") for t in items]
    return "；".join(f"{i + 1}.{t}" for i, t in enumerate(items)) + "。"


# ----------------------------- 版式常量 -----------------------------

# 状态色（与 gb_layout.OK_FILL 同值，供 auto_advice 判定达标使用）
OK_FILL = "C6EFCE"

# ----------------------------- GB/T 9704 版式构件 -----------------------------
# 自建 OOXML 骨架，版式参数见 gb_layout.py：A4/上37下35左28右26mm、仿宋_GB2312 三号、
# 固定行距 28pt、首行缩进 2 字、一级黑体不加粗/二级楷体加粗/三级仿宋加粗、
# 表格宋体 9pt（密集 8.5pt）+ 表头 D9D9D9 灰底跨页重复、信号灯 C6EFCE/FFEB9C/FFC7CE、
# 页眉项目简称+报告名（宋体小五加下划线）、页脚居中页码+右侧数据支持、首页不同。
# 结构：封面 / 一、报告结论（表1 六项）/ 二、核验要点（表2 核验·表3 关键指标）/
#       三、当日情况 / 四、管理建议 —— 分页 2 处（封面后、结论页后）。

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gb_layout as G  # noqa: E402


def _wrap_cn(text, per_line):
    """按字数折行（中文等宽），用于封面长项目名。"""
    text = text or ""
    return [text[i:i + per_line] for i in range(0, len(text), per_line)] or [""]


def _wrap_smart(text, per_line):
    """封面长项目名折行：在两行区间内优先取语义断点（“建设项目 / 工程 / 、/ 及”
    之后），避免“建设|项目”这类把词切断的硬折行；无合适断点才退回等字数折行。"""
    t = (text or "").strip()
    n = len(t)
    if n <= per_line:
        return [t]
    if n <= per_line * 2:
        lo = max(6, per_line - 8)
        best = 0
        for kw in ("建设项目", "工程", "、", "及"):
            idx = t.rfind(kw, lo, per_line)
            if idx > 0 and idx + len(kw) <= per_line:
                best = max(best, idx + len(kw))
        if best:
            return [t[:best], t[best:]]
    return _wrap_cn(t, per_line)


def _short_name(title, cfg):
    """页眉项目简称：配置项优先，其次从全称里语义提取
    （“贷款”后的地名段到“建设项目/工程”为止），最后才截前 12 字。
    直接截字会出现“亚洲开发银行贷款贵阳市中”这种断词。"""
    s = (cfg.get("项目简称") or "").strip()
    if s:
        return s
    t = (title or "").strip()
    tail = t.split("贷款")[-1] if "贷款" in t else t
    for kw in ("建设项目", "工程"):
        i = tail.find(kw)
        if i > 0:
            seg = tail[:i + len(kw)]
            if 4 <= len(seg) <= 24:
                return seg
    return t[:12]


def _team_brief(recs, limit=3):
    """名单的班组维度摘要：'外墙涂料14人'；多班组按人数降序。"""
    if not recs:
        return ""
    cnt = {}
    for r in recs:
        t = r.get("team") or "未分组"
        cnt[t] = cnt.get(t, 0) + 1
    parts = [f"{t}{n}人" for t, n in sorted(cnt.items(), key=lambda x: (-x[1], x[0]))]
    return "、".join(parts[:limit])


def _gb_cover(title, short, cfg, day_cn):
    """封面（首页不同：无页眉页脚）：单位名 → 项目全称 → 红色反线 → 报告名 →
    报告期 → 编制信息 → 落款。垂直节奏全部显式给值（不继承 Normal 行距），
    总高控制在版心 637pt 内，避免溢出一个空页。"""
    company = cfg.get("公司名称") or DEFAULT_CONFIG["公司名称"]
    b = [G.para('', line=400, after=0)]
    b.append(G.para(G.run(company, font=G.F_SONG, sz=G.SZ_S3, color=G.C_BLACK, spacing=60),
                    jc="center", after=200, line=400))
    lines = _wrap_smart(title, 28)
    for i, ln in enumerate(lines):
        b.append(G.para(G.run(ln, font=G.F_HEI, sz=30, bold=False, color=G.C_BLACK),
                        jc="center", after=(40 if i < len(lines) - 1 else 200), line=500))
    # 红色反线（GB 公文报头分隔线）
    b.append(G.para('', after=180, line=140,
                    pbdr=f'<w:pBdr><w:bottom w:val="single" w:sz="18" w:space="6" '
                         f'w:color="{G.C_RED}"/></w:pBdr>'))
    b.append(G.para(G.run("劳资管理日报", font=G.F_HEI, sz=G.SZ_Y1, bold=False,
                          color=G.C_BLACK, spacing=120),
                    jc="center", after=280, line=720))
    b.append(G.para(G.run(f"报告期　{day_cn}", font=G.F_SONG, sz=G.SZ_S3, color=G.C_BLACK),
                    jc="center", after=360, line=400))

    info = [("项目编号", cfg.get("项目编号") or "—"),
            ("劳资专管员", cfg.get("劳资专管员") or "—"),
            ("统计口径", "实名制考勤 + 六项制度平台数据"),
            ("数据来源", "贵州省建筑工人管理服务信息平台")]
    wc = [1600, 4600]
    rows = ''
    for k, v in info:
        rows += G.trow([k, v], wc, jcs=["right", "left"],
                       colors=[G.C_GRAY, G.C_BLACK], sz=24)
    b.append(G.table(rows, wc, cell_mar=(40, 40, 40, 40), borders=False))
    b.append(G.para("", line=520, after=0) * 8)
    b.append(G.para(G.run("编制单位　" + company, font=G.F_SONG, sz=G.SZ_S4, color=G.C_BLACK),
                    jc="center", after=80, line=400))
    b.append(G.para(G.run(day_cn, font=G.F_SONG, sz=G.SZ_S4, color=G.C_BLACK),
                    jc="center", line=400))
    return ''.join(b)


def _gb_conclusion(summary, day_cn):
    """结论页正文：总体结论 / 异常事项 / 数据说明 / 异动提示。"""
    six = summary.get("六项状态") or []
    att = summary.get("考勤") or {}
    added = (summary.get("新增") or {}).get("detail") or []
    left = (summary.get("离场") or {}).get("detail") or []
    edu = summary.get("岗前教育")
    roster = summary.get("roster_size")
    n_att = att.get("count")
    ok = [r for r in six if G.status_light(r["status"])[2] == "ok"]
    bad = [r for r in six if G.status_light(r["status"])[2] != "ok"]
    edu_n = len(edu) if isinstance(edu, list) else None

    p = []
    s1 = (f"采集时项目花名册记录数{str(roster) + '条' if roster is not None else '待核实'}（不代表历史在岗人数），"
          f"当日实名制考勤{str(n_att) + '人（劳务人员）' if n_att is not None else '待核实'}，"
          + (f"六项制度达标{len(ok)}项" if six else "六项制度状态待核实"))
    if bad:
        s1 += "、" + "、".join(f"{r['name']}{r['status']}" for r in bad) + f"{len(bad)}项"
    s1 += f"；当日新增进场{str(len(added)) + '人' if summary.get('新增') is not None else '待核实'}，离场退场{str(len(left)) + '人' if summary.get('离场') is not None else '待核实'}，岗前教育{str(edu_n) + '场次' if edu_n is not None else '待核实'}。"
    p.append(s1)

    if bad:
        parts = []
        for r in bad:
            note = (r.get("note") or "待核实").strip().rstrip("。")
            parts.append(f"{r['name']}为{r['status']}：{note}")
        p.append("；".join(parts) + "。该项属制度落实层面的合规缺口，建议列为当月首要整改事项。")

    tail = ""
    if added:
        tail += (f"新增进场{len(added)}人集中于{_team_brief(added) or '相关班组'}，应于三个工作日内完成"
                 "实名制登记、劳动合同签订与考勤录入的完整性核验。")
    if tail:
        p.append(tail)
    return p


def _gb_table_indicator(summary):
    """表1 六项制度达标情况：状态列打信号灯色块。"""
    six = summary.get("六项状态") or []
    if not six:
        return [G.body("本日制度状态待核实。")]
    w = [2400, 1700, 4744]
    rows = G.thead(["制度指标", "达标状态", "说明"], w)
    for r in six:
        fill, txt, _k = G.status_light(r["status"])
        note = "—" if fill == G.OK_FILL else (r.get("note") or "待核实")
        rows += G.trow([r["name"], r["status"], note], w,
                       fills=[None, fill, None],
                       jcs=["center", "center", "left"],
                       colors=[G.C_BLACK, txt, G.C_BLACK])
    out = [G.tcap("表 1　六项制度达标情况"),
           G.table(rows, w), G.tbl_spacer()]
    if any(G.status_light(r["status"])[2] != "ok" for r in six):
        out.append(G.tnote("注：状态色块绿色为已达标、橙色为预警或限期整改、红色为未达标；"
                           "说明栏为平台回填原因，已达标的以“—”表示。"))
    return out


def day_cn_placeholder(summary):
    d = summary.get("date") or ""
    try:
        dt = _dt.date.fromisoformat(d)
        return f"{dt.year}年{dt.month}月{dt.day}日"
    except Exception:
        return ""


def _gb_table_kpi(summary, day_cn):
    """表3 关键指标一览：单表头 7 列（避免两行表头拉高页面）。"""
    att = summary.get("考勤") or {}
    roster = summary.get("roster_size")
    n_att = att.get("count")
    added = (summary.get("新增") or {}).get("count")
    left = (summary.get("离场") or {}).get("count")
    edu = summary.get("岗前教育")
    six = summary.get("六项状态") or []
    ok = sum(1 for r in six if G.status_light(r["status"])[2] == "ok")
    exc = len(att.get("excluded_non_labour") or [])
    w = [1263, 1263, 1263, 1263, 1264, 1264, 1264]
    heads = ["采集时花名册记录", "当日考勤", "新增进场",
             "离场退场", "制度达标", "岗前教育", "排除非劳务"]
    def show(value, unit):
        return f"{value}{unit}" if value is not None else "待核实"
    vals = [show(roster, "条"), show(n_att, "人"), show(added, "人"),
            show(left, "人"), f"{ok}/{len(six)}" if six else "待核实", show(len(edu) if isinstance(edu, list) else None, "场"),
            show(exc if summary.get("考勤") is not None else None, "人")]
    rows = G.thead(heads, w) + G.trow(vals, w, fonts=[G.F_HEI] * 7)
    return [G.tcap("表 3　当日关键指标一览"), G.table(rows, w), G.tbl_spacer(),
            G.tnote("注：花名册为采集时记录，不代表历史在岗人数；考勤人数按当日打卡记录去重统计，仅计劳务人员；"
                    "管理及监理人员按口径排除，不计入考勤统计。")]


def _gb_table_check(summary):
    """表3 核验要点：序号 / 核验事项 / 当日结论 / 数据来源与依据。"""
    att = summary.get("考勤") or {}
    n_att = att.get("count")
    added = (summary.get("新增") or {}).get("detail") or []
    left = (summary.get("离场") or {}).get("detail") or []
    edu = summary.get("岗前教育")
    six = summary.get("六项状态") or []
    ok = [r for r in six if G.status_light(r["status"])[2] == "ok"]
    bad = [r for r in six if G.status_light(r["status"])[2] != "ok"]
    exc = att.get("excluded_non_labour") or []

    rows_data = [
        ("六项制度状态",
         (f"达标{len(ok)}项" + (f"，{('、'.join(r['name'] for r in bad))}需整改" if bad else "，无异常")) if six else "待核实",
         "平台项目制度合规判定结果"),
        ("待整改事项",
         ("；".join(f"{r['name']}（{r['status']}）" for r in bad) + "限时整改") if bad else ("无" if six else "待核实"),
         "以平台判定与回填原因为依据"),
        ("实名制考勤",
         (f"{n_att}人" + (f"（另排除管理及监理{len(exc)}人）" if exc else "")) if n_att is not None else "待核实",
         "当日打卡记录，经人员类别核验后去重，仅计劳务人员"),
        ("新增进场", (f"{len(added)}人" + (f"（{_team_brief(added)}）" if added else "，当日无新增")) if summary.get("新增") is not None else "待核实",
         "平台当日进场登记名单"),
        ("离场退场", (f"{len(left)}人" + (f"（{_team_brief(left)}）" if left else "，当日无离场")) if summary.get("离场") is not None else "待核实",
         "平台当日离场登记名单"),
        ("岗前教育",
         (f"{len(edu)}场" + (f"，覆盖{sum(len(r['people']) for r in edu)}人" if edu else "")) if isinstance(edu, list) else "待核实",
         "班组晨会记录，按班组去重汇总"),
    ]
    w = [600, 1800, 2900, 3544]
    rows = G.thead(["序号", "核验事项", "当日结论", "数据来源与依据"], w)
    for i, (a, b, c) in enumerate(rows_data, 1):
        rows += G.trow([str(i), a, b, c], w, jcs=["center", "left", "left", "left"])
    out = [G.tcap("表 2　当日数据核验要点"), G.table(rows, w), G.tbl_spacer(),
           G.tnote("注：本表逐项标注数据来源，任一项与现场实际不符时以纸质台账为准并反馈修正。")]
    return out


def _gb_situation(summary):
    """三、当日情况：（一）考勤 （二）异动（1./2.三级）（三）岗前教育。"""
    att = summary.get("考勤") or {}
    detail = att.get("detail") or []
    added = (summary.get("新增") or {}).get("detail") or []
    left = (summary.get("离场") or {}).get("detail") or []
    edu = summary.get("岗前教育")
    exc = att.get("excluded_non_labour") or []
    teams = {}
    for r in detail:
        t = r.get("team") or "未分组"
        teams[t] = teams.get(t, 0) + 1
    b = [G.h1("三", "当日情况")]

    b.append(G.h2("（一）当日考勤情况"))
    if detail:
        tl = "、".join(f"{t}{n}人" for t, n in sorted(teams.items(), key=lambda x: (-x[1], x[0])))
        s = f"当日实名制考勤劳务人员{len(detail)}人，分布于{len(teams)}个班组，其中{tl}。"
        if exc:
            s += f"另管理及监理人员{len(exc)}人已按统计口径排除，不计入考勤。"
        b.append(G.body(s))
    elif summary.get("考勤") is not None:
        b.append(G.body("当日无劳务人员实名制考勤记录。"))
    else:
        b.append(G.body("当日考勤数据待核实。"))

    b.append(G.h2("（二）人员异动情况"))
    b.append(G.h3("1", "新增进场人员"))
    if added:
        tn = _team_brief(added)
        if len(added) > 8:
            b.append(G.body(f"当日新增进场{len(added)}人，涉及{tn}，"
                            "实名制登记与劳动合同签订情况需逐人核验。"))
        else:
            b.append(G.body(f"当日新增进场{len(added)}人，涉及{tn}。名单如下：{_names_line(added)}。"))
    elif summary.get("新增") is not None:
        b.append(G.body("当日无新增进场人员。"))
    else:
        b.append(G.body("当日新增进场情况待核实。"))
    b.append(G.h3("2", "离场退场人员"))
    if left:
        tn = _team_brief(left)
        if len(left) > 8:
            b.append(G.body(f"当日离场退场{len(left)}人，涉及{tn}，"
                            "退场结算与花名册更新情况需逐人核验。"))
        else:
            b.append(G.body(f"当日离场退场{len(left)}人，涉及{tn}。名单如下：{_names_line(left)}。"))
    elif summary.get("离场") is not None:
        b.append(G.body("当日无离场退场人员。"))
    else:
        b.append(G.body("当日离场退场情况待核实。"))

    b.append(G.h2("（三）岗前教育使用班组"))
    if isinstance(edu, list) and edu:
        b.append(G.body(f"当日开展岗前教育（班组晨会）{len(edu)}场，覆盖"
                        f"{sum(len(r['people']) for r in edu)}人，情况如下："))
        for i, r in enumerate(edu, 1):
            names = "、".join(r["people"]) if r.get("people") else "—"
            b.append(G.body(G.run(f"{i}. ", font=G.F_FS, sz=G.SZ_S3, bold=True)
                            + G.run(f"{r['team']}，识别{r.get('face_count', 0)}人次：{names}。",
                                    font=G.F_FS, sz=G.SZ_S3), after=40))
    elif edu is None:
        b.append(G.body("当日岗前教育情况待核实。"))
    else:
        b.append(G.body("当日无岗前教育（班组晨会）记录。"))
    return b


def _names_line(recs, per=8):
    """名单：同班组时班组只在末尾标注一次，超过 8 人按班组汇总。"""
    if not recs:
        return "无"
    if len(recs) > per:
        return f"共{len(recs)}人，{_team_brief(recs)}"
    teams = {r.get("team") or "" for r in recs}
    if len(teams) == 1:
        t = next(iter(teams))
        return "、".join(r["name"] for r in recs) + (f"（{t}）" if t else "")
    return "、".join(r["name"] + (f"（{r['team']}）" if r.get("team") else "") for r in recs)


def _gb_advice(advice):
    """四、管理建议：逐条 1./2. 编号（仿宋三号加粗），正文仿宋三号。"""
    b = [G.h1("四", "管理建议")]
    parts = [p for p in re.split(r"[；;]\s*(?=\d+[\.、．])", advice or "") if p.strip()]
    if len(parts) <= 1:
        parts = [p for p in re.split(r"(?<=[；;])\s*", advice or "") if p.strip()]
    if not parts:
        return b + [G.body("暂无。")]
    for seg in parts:
        seg = seg.strip("；; \n")
        if not seg:
            continue
        m = re.match(r"^(\d+)[\.、．]\s*(.*)$", seg, re.S)
        if m:
            txt = m.group(2).strip()
            if txt and not txt.endswith(("。", "；", "！", "？")):
                txt += "。"
            b.append(G.body(G.run(f"{m.group(1)}. ", font=G.F_FS, sz=G.SZ_S3, bold=True)
                            + G.run(txt, font=G.F_FS, sz=G.SZ_S3), after=60))
        else:
            seg = seg if seg.endswith(("。", "；", "！", "？")) else seg + "。"
            b.append(G.body(seg, after=60))
    return b


def build_gb_body(title, short, cfg, summary, day_cn, advice):
    """GB/T 9704 版正文：封面 →[分页] 结论 →[分页] 核验要点 → 当日情况 → 管理建议。"""
    b = [_gb_cover(title, short, cfg, day_cn)]
    b.append(G.h1("一", "报告结论", page_break=True))
    for s in _gb_conclusion(summary, day_cn):
        b.append(G.body(s, after=60))
    b += _gb_table_indicator(summary)

    b.append(G.h1("二", "核验要点", page_break=True))
    b.append(G.body("下表逐项列示当日各项数据的核验结论与来源，供项目劳资管理机构比对确认。",
                    after=60))
    b += _gb_table_check(summary)
    b += _gb_table_kpi(summary, day_cn)

    b += _gb_situation(summary)
    b += _gb_advice(advice)
    return ''.join(b)




# ----------------------------- 主流程 -----------------------------

def main():
    ap = argparse.ArgumentParser(
        description="劳资日报生成（GB/T 9704 公文版式，自建 OOXML，不依赖 docx 模板）")
    ap.add_argument("--date", default="today", help="数据日期（YYYYMMDD/YYYY-MM-DD/today，缺省今天）")
    ap.add_argument("--project-name", default=None, help="qxb 项目名（多项目必填）")
    ap.add_argument("--project-id", default=None, help="qxb 项目 ID（显式覆盖，可省）")
    ap.add_argument("--project-code", default=None,
                    help="项目编号（显式覆盖；缺省依次取 config、平台项目信息，均缺失则留空）")
    ap.add_argument("--config", default=os.path.join(SKILL_DIR, "scripts", "report_config.json"))
    ap.add_argument("--out", default=None, help="输出 docx 路径")
    ap.add_argument("--advice", default="", help="管理建议文本（阶段2回填）")
    ap.add_argument("--fill-from", default=None, help="复用首轮 JSON 只做填充（零 MCP 调用）")
    ap.add_argument("--json", dest="json_out", default=None, help="结构化数据 JSON 输出路径")
    args = ap.parse_args()

    day = parse_date(args.date)
    day_cn = f"{day.year}年{day.month}月{day.day}日"
    day_s = str(day)

    if args.fill_from:
        with open(args.fill_from, encoding="utf-8") as f:
            payload = json.load(f)
        cfg = payload.get("config", dict(DEFAULT_CONFIG))
        if args.project_code:
            cfg["项目编号"] = args.project_code.strip()
        summary = payload.get("data", {})
        title = payload.get("title", cfg.get("project_name", ""))
        # 旧版 JSON 的 note 可能留着“202609月”这类未格式化原文，出稿前统一归一化（幂等）
        for r in (summary.get("六项状态") or []):
            if r.get("note"):
                r["note"] = _fmt_note(r["note"])
        # 复用 JSON 时，--date 缺省应取 JSON 的数据日期，而不是今天
        if args.date == "today" and summary.get("date"):
            day = parse_date(summary["date"])
            day_cn = f"{day.year}年{day.month}月{day.day}日"
            day_s = str(day)
    else:
        cfg = load_config(args.config)
        ds = get_datasource(cfg, args.project_name, args.project_id)
        # 项目全称 + 劳资专管员：project_meta（fullName + 五方人员 labour 岗位），
        # config 仅作取数失败时的兜底；项目编号从项目信息多候选动态解析
        try:
            meta = ds.project_meta()
        except Exception:
            meta = {}
        title = (str(meta.get("项目名称") or "").strip()
                 or (args.project_name or cfg.get("project_name") or "").strip())
        labour = str(meta.get("劳资专管员") or "").strip() or str(cfg.get("劳资专管员") or "").strip()
        cfg["劳资专管员"] = labour  # 回写，供 --fill-from 复用
        # 项目编号随项目动态取值，Skill 内不内置任何具体编号；回写供 --fill-from 复用
        cfg["项目编号"] = resolve_project_code(meta, cfg, args.project_code)

        # 花名册原始行一次拉取、两处消费：①人员类型过滤（01=管理等非劳务不进考勤）②进离场日期
        roster_rows = fetch_roster_raw(ds)
        labour_type = {}
        for w in roster_rows:
            n = str(w.get("name") or "").strip()
            t = str(w.get("type") or "").strip()
            if not n:
                continue
            if t == "03":
                labour_type[n] = "03"
            elif n not in labour_type:
                labour_type[n] = t

        on_site, leave_marked, att_excluded = fetch_day_attendance(ds, day, labour_type)
        added, left, roster_size = roster_changes(ds, day, rows=roster_rows)
        # 新增/离场主口径：2026-11-04 新工具 entry/exit_workers_list；
        # 花名册日期比对（roster_changes）降级为兜底。离场实测修复了
        # contract_persons endDate 恒空的盲区（10-10 实测离场 21 人）。
        api_added, api_left = fetch_entry_exit(ds, day)
        if api_added is not None:
            added = [dict(r, src="进场名单接口") for r in api_added]
        if api_left is not None:
            left = [dict(r, src="离场名单接口") for r in api_left]
        six = fetch_six_status(ds)
        edu = fetch_pre_education(ds, day)
        # 离场并集兜底：打卡流水"(离场)"标记（去重，标注来源）
        seen = {r["name"] for r in left}
        for r in leave_marked:
            if r["name"] not in seen:
                left.append({"name": r["name"], "team": r.get("team", ""),
                             "src": "打卡流水离场标记"})
                seen.add(r["name"])

        summary = {
            "date": day_s,
            "project_id": getattr(ds, "project_id", ""),
            "六项状态": six,  # None=接口未返回（该块不插行）；[{name,status,note}]
            "考勤": {"count": len(on_site), "names": [r["name"] for r in on_site],
                     "detail": on_site,
                     "excluded_non_labour": att_excluded,
                     "excluded_note": f"已排除非劳务人员（type=01 管理岗/监理等）{len(att_excluded)}人，不计入考勤"},
            "新增": {"count": len(added), "detail": added},
            "离场": {"count": len(left), "detail": left},
            "岗前教育": edu,  # None=接口失败待核实；[]=当日无记录；[{team,people,face_count}]
            "roster_size": roster_size,
            "notes": ["新增口径：qxb_entry_workers_list（state=1，当日入职且当前在职），"
                      "接口失败回退花名册 beginDate==当日",
                      "离场口径：qxb_exit_workers_list（state=-1，endDate=离职时间），"
                      "兜底=当日流水姓名带(离场)后缀；2026-11-04 起修复此前"
                      "contract_persons endDate 恒空的盲区",
                      "岗前教育口径：qxb_pre_job_education_list（班组晨会，2026-11-04 新工具），"
                      "按班组去重、汇总识别人员"],
        }

    # 管理建议：--advice 人工建议优先；缺省=引擎按当日数据实时生成
    advice_source = "manual" if (args.advice or "").strip() else "auto"
    advice = (args.advice or "").strip() or auto_advice(summary)
    short = _short_name(title, cfg)
    body = build_gb_body(title, short, cfg, summary, day_cn, advice)

    out = args.out
    if not out:
        out_dir = cfg.get("输出目录") or os.getcwd()
        out = os.path.join(out_dir, f"日报_{day.strftime('%Y%m%d')}.docx")
    G.write_docx(out, body,
                 header_text=f"{short}　劳资管理日报",
                 footer_right=f"数据支持：{cfg.get('公司名称') or DEFAULT_CONFIG['公司名称']}")
    print(f"[ok] 日报已生成：{out}")

    if args.json_out:
        payload = {"title": title, "config": cfg, "data": summary,
                   "advice": advice, "advice_source": advice_source}
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)) or ".", exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"[ok] 数据 JSON：{args.json_out}")


if __name__ == "__main__":
    main()
