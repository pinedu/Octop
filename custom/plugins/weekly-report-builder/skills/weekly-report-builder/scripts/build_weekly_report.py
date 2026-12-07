#!/usr/bin/env python3
"""劳资周报生成引擎（weekly-report-builder）

按 wage-pay-judge / month-report-builder 的工资预估口径，用「工种行情区间中价 ×
去重考勤天数」估算上一个完整自然周的人工费与本月已累计人工费。

版式复用 daily-report-builder/scripts/gb_layout.py（GB/T 9704 自建 OOXML），
业务口径 helper 复用 build_daily_report.py（劳务判据 / 花名册原始行 / 封面折行），
数据层复用 wage-pay-judge/scripts/datasource_qxb.py（qxb MCP，串行 5 秒铁律）。
三者均不复制、不修改。

两阶段：
  阶段1  python build_weekly_report.py --data <工作空间> --json out.json
  阶段2  python build_weekly_report.py --fill-from out.json --out 周报.docx
"""

import argparse
import datetime as dt
import json
import os
import re
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HOME = os.path.expanduser("~")


def _resolve_sibling_scripts(skill_slug: str, marker_file: str) -> str:
    """Resolve sibling skill scripts across workspace skills/, repo plugins/, and legacy ~/.workbuddy."""
    candidates = [
        os.path.normpath(os.path.join(SKILL_DIR, "..", skill_slug, "scripts")),
        os.path.normpath(
            os.path.join(SKILL_DIR, "..", "..", "..", skill_slug, "skills", skill_slug, "scripts")
        ),
        os.path.join(_HOME, ".workbuddy", "skills", skill_slug, "scripts"),
    ]
    for path in candidates:
        if os.path.isfile(os.path.join(path, marker_file)):
            return path
    return candidates[0]


WAGE_SCRIPTS = _resolve_sibling_scripts("wage-pay-judge", "datasource_qxb.py")
DAILY_SCRIPTS = _resolve_sibling_scripts("daily-report-builder", "gb_layout.py")

DEFAULT_CONFIG = {
    "project_name": "",
    "项目全称": "",
    "项目简称": "",
    "项目编号": "520115ZFJS153",
    "劳资专管员": "",
    "公司名称": "贵州薪莫愁数据有限公司",
    "输出目录": "",
}

LEAVE_SUFFIX = re.compile(r"\s*[（(]\s*离场\s*[)）]\s*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LABOUR_TYPE_CODE = "03"

# 周报自带参考文件（从 wage-pay-judge/references 原样复刻，判定工种时以此为依据）
REF_DIR = os.path.join(SKILL_DIR, "references")
PRICE_REF = os.path.join(REF_DIR, "工种单价预估范围.md")
ALIAS_REF = os.path.join(REF_DIR, "工种别名映射.md")


# ----------------------------- 复用层（不复制实现） -----------------------------

def _load_reused_modules():
    """把日报 scripts 目录挂进 sys.path，加载版式与口径 helper。"""
    for p in (DAILY_SCRIPTS,):
        if not os.path.isdir(p):
            raise SystemExit(f"[error] 找不到 daily-report-builder 目录：{p}")
        if p not in sys.path:
            sys.path.insert(0, p)
    import build_daily_report as DR  # noqa: E402
    import gb_layout as G  # noqa: E402
    return G, DR


def _get_datasource(cfg, project_name, project_id, data_dir):
    """qxb 数据源：project_id 运行时从当前账号解析，不落配置。"""
    if not os.path.isdir(WAGE_SCRIPTS):
        raise SystemExit(f"[error] 找不到 wage-pay-judge 数据源目录：{WAGE_SCRIPTS}")
    if WAGE_SCRIPTS not in sys.path:
        sys.path.insert(0, WAGE_SCRIPTS)
    from datasource_qxb import QxbMcpDataSource  # noqa: E402
    qcfg = {"project_name": project_name or cfg.get("project_name") or ""}
    if project_id:
        qcfg["project_id"] = project_id
    return QxbMcpDataSource(data_dir or "", qcfg)


def _team_to_gong():
    if WAGE_SCRIPTS not in sys.path:
        sys.path.insert(0, WAGE_SCRIPTS)
    from datasources import team_to_gong  # noqa: E402
    return team_to_gong


# ----------------------------- 参考文件读取（工种判定依据） -----------------------------

def load_price_reference():
    """references/工种单价预估范围.md → {工种: (下限, 上限, 工种说明)}。"""
    rows = {}
    if not os.path.exists(PRICE_REF):
        print(f"[warn] 缺少参考文件：{PRICE_REF}", file=sys.stderr)
        return rows
    with open(PRICE_REF, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s.startswith("|"):
                continue
            parts = [p.strip() for p in s.strip("|").split("|")]
            if len(parts) < 5:
                continue
            try:
                lo, hi = float(parts[-2]), float(parts[-1])
            except ValueError:
                continue
            gong = parts[1]
            if not gong or (lo == 0 and hi == 0):
                continue
            rows[gong] = (lo, hi, "|".join(parts[2:-2]))
    return rows


def load_alias_reference():
    """references/工种别名映射.md → {源工种名: 标准工种名}（只取「别名」行）。"""
    alias = {}
    if not os.path.exists(ALIAS_REF):
        print(f"[warn] 缺少参考文件：{ALIAS_REF}", file=sys.stderr)
        return alias
    with open(ALIAS_REF, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s.startswith("|"):
                continue
            cols = [c.strip() for c in s.strip("|").split("|")]
            if len(cols) < 3:
                continue
            src, tgt, typ = cols[0], cols[1], cols[2]
            if typ == "别名" and src and tgt and not src.startswith("*"):
                alias[src] = tgt
    return alias


def canonical_gong(name, price, alias):
    """先按《工种别名映射》归一，再精确匹配单价表；返回 (标准工种, 是否命中)。"""
    if not name:
        return "", False
    tgt = alias.get(name, name)
    return tgt, tgt in price


_TEAM_NOISE = ("班组", "施工", "作业", "项目部")


def infer_gong_by_reference(team, ref_rows, price):
    """班组名 → 工种：对照参考文件的工种说明做「唯一命中」推断（保守）。

    按 4/3 字连续片段由长到短扫描，只统计恰好命中一个工种的片段；
    不启用 2 字片段（「外墙」这类泛词会误命中壁画师），更短的工艺词请登记进别名表。
    某长度层一旦有命中即停止下探；该层所有命中指向同一工种才采用，否则交回「其它」兜底。
    """
    t = str(team or "")
    for w in _TEAM_NOISE:
        t = t.replace(w, "")
    t = t.replace("班", "").replace("组", "")
    if len(t) < 3:
        return ""
    for n in (4, 3):
        if len(t) < n:
            continue
        votes = {}
        for i in range(len(t) - n + 1):
            frag = t[i:i + n]
            hits = {g for g, (_lo, _hi, desc) in ref_rows.items()
                    if g in price and (frag in g or frag in desc)}
            if len(hits) == 1:
                g = next(iter(hits))
                votes[g] = votes.get(g, 0) + 1
        if votes:
            return next(iter(votes)) if len(votes) == 1 else ""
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


def _can_write(path):
    if not os.path.exists(path):
        return True
    try:
        with open(path, "r+b"):
            pass
        return True
    except OSError:
        return False


def _writable_path(path):
    """本地文档预览会独占锁住 docx/xlsx，令整个出稿中断。
    写不进去时自动改出「_修订」副本，保证四个产物全部落地（2026-11-10 加固）。"""
    if _can_write(path):
        return path
    root, ext = os.path.splitext(path)
    alt, i = root + "_修订" + ext, 2
    while os.path.exists(alt) and not _can_write(alt):
        alt, i = f"{root}_修订{i}{ext}", i + 1
    print(f"[warn] {os.path.basename(path)} 被占用，改出：{os.path.basename(alt)}",
          file=sys.stderr)
    return alt


# ----------------------------- 日期与区间 -----------------------------

def _d(s):
    return dt.date(int(s[:4]), int(s[5:7]), int(s[8:10]))


def _cn(s):
    d = _d(s) if isinstance(s, str) else s
    return f"{d.year}年{d.month}月{d.day}日"


def _n8(s):
    return s.replace("-", "")


def resolve_week(week_arg, run_date_arg):
    """返回 (week_begin, week_end, month_start, month_end, pull_begin, pull_end) 六个 YYYY-MM-DD 字符串。"""
    if run_date_arg:
        digits = re.sub(r"\D", "", run_date_arg)
        if len(digits) != 8:
            raise SystemExit(f"[error] --run-date 需 YYYYMMDD：{run_date_arg}")
        run = dt.date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
    else:
        run = dt.date.today()
    if week_arg:
        parts = [re.sub(r"\D", "", p) for p in re.split(r"[-~—至]", week_arg)]
        parts = [p for p in parts if len(p) == 8]
        if len(parts) == 1:
            anchor = dt.date(int(parts[0][:4]), int(parts[0][4:6]), int(parts[0][6:8]))
            wb = anchor - dt.timedelta(days=anchor.weekday())
            we = wb + dt.timedelta(days=6)
        elif len(parts) >= 2:
            wb = dt.date(int(parts[0][:4]), int(parts[0][4:6]), int(parts[0][6:8]))
            we = dt.date(int(parts[1][:4]), int(parts[1][4:6]), int(parts[1][6:8]))
        else:
            raise SystemExit(f"[error] --week 需 YYYYMMDD-YYYYMMDD：{week_arg}")
    else:
        this_monday = run - dt.timedelta(days=run.weekday())
        wb = this_monday - dt.timedelta(days=7)
        we = this_monday - dt.timedelta(days=1)
    if we < wb:
        raise SystemExit("[error] 报告周结束日早于开始日")
    # 本月 = 报告周周日所在月；累计区间 = 本月 1 日 ~ 上周日
    ms = dt.date(we.year, we.month, 1)
    me = we
    pb = min(wb, ms)
    pe = we
    return (str(wb), str(we), str(ms), str(me), str(pb), str(pe), str(run))


# ----------------------------- 取数（一次区间拉取） -----------------------------

def fetch_range_items(ds, pull_begin, pull_end, cache_dir, refresh=False):
    """一次拉全区间打卡流水，落磁盘缓存（临时文件 + 原子替换）。"""
    key = f"weekly_att_{_n8(pull_begin)}_{_n8(pull_end)}.json"
    path = os.path.join(cache_dir, key)
    if not refresh and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            print(f"[cache] 复用区间流水缓存：{path}（{len(d.get('items') or [])} 条，"
                  f"拉取于 {d.get('fetched_at') or '未知'}）")
            return d.get("items") or []
        except Exception as e:
            print(f"[warn] 缓存损坏（{e}），重新拉取", file=sys.stderr)
    items = ds._items(
        "qxb_attendance_records_list",
        {"projectId": ds.project_id,
         "begin": f"{pull_begin} 00:00:00", "end": f"{pull_end} 23:59:59"},
        label=f"attendance {pull_begin}~{pull_end}")
    os.makedirs(cache_dir, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"fetched_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                   "begin": pull_begin, "end": pull_end, "items": items},
                  f, ensure_ascii=False)
    os.replace(tmp, path)
    print(f"[cache] 区间流水已缓存：{path}（{len(items)} 条）")
    return items


# ----------------------------- 业务计算 -----------------------------

def build_dataset(ds, DR, cfg, wk, cross_check=True, refresh=False):
    week_begin, week_end, month_start, month_end, pull_begin, pull_end, run_date = wk
    items = fetch_range_items(ds, pull_begin, pull_end, _cache_dir(ds), refresh=refresh)

    # ---- 花名册原始行一次拉取，三处消费：工种 / 班组 / 人员类型码（计算口径不变） ----
    def _mask_id(v):
        s = str(v or "").strip()
        return s[:6] + "********" + s[-4:] if len(s) >= 10 else s

    def _mask_phone(v):
        s = str(v or "").strip()
        return s[:3] + "****" + s[-4:] if len(s) >= 7 else s

    def _build_profiles(rows):
        out = {}
        for w in rows or []:
            nm = LEAVE_SUFFIX.sub(
                "", str(w.get("name") or w.get("personName") or "").strip()).strip()
            if not nm:
                continue
            out.setdefault(nm, {
                "id_card": _mask_id(w.get("idCardNo") or w.get("idCard")),
                "phone": _mask_phone(w.get("phone") or w.get("mobile")),
                "position": str(w.get("position") or "").strip(),
                "roster_gong": str(w.get("workType") or w.get("workKindName") or "").strip(),
                "entry_date": str(w.get("beginDate") or "").strip()[:10],
            })
        return out

    roster_rows = DR.fetch_roster_raw(ds)
    labour_type, gong_by_nt, gong_by_name = {}, {}, {}
    for w in roster_rows:
        name = str(w.get("name") or w.get("personName") or "").strip()
        if not name:
            continue
        team = str(w.get("teamName") or "").strip()
        gong = str(w.get("workType") or w.get("workKindName") or "").strip()
        t = str(w.get("type") or "").strip()
        if t == LABOUR_TYPE_CODE:
            labour_type[name] = LABOUR_TYPE_CODE
        elif name not in labour_type:
            labour_type[name] = t
        if gong:
            gong_by_nt.setdefault(name + "|" + team, gong)
            gong_by_name.setdefault(name, []).append(gong)

    # 人员档案单独补拉：workers_list 单页只回 100 行且不含证件号/电话，
    # 完整 142 人档案在 contract_persons_list（该端点可靠，允许 _items）。
    # 只用于附件展示字段，不回写工种/单价解析，避免改动既有计算口径。
    try:
        profile_rows = ds._items("qxb_contract_persons_list",
                                 {"projectId": ds.project_id},
                                 label="weekly_contract_persons") or []
    except Exception as e:
        print(f"[warn] 人员档案补拉失败（{e}），退回花名册已有字段", file=sys.stderr)
        profile_rows = []
    profiles = _build_profiles(profile_rows) if profile_rows else _build_profiles(roster_rows)

    # 工种判定依据：周报自带 references（价格锚 / 别名归一 / 工种说明），
    # 项目本地单价表优先级更高，reference 负责兜底与补齐缺失工种。
    ref_rows = load_price_reference()
    alias = load_alias_reference()
    price = {**{g: (lo, hi) for g, (lo, hi, _desc) in ref_rows.items()},
             **ds.price_table()}
    team_to_gong = _team_to_gong()

    # ---- 打卡流水 → 逐人逐日去重 ----
    records = {}
    seen = set()
    for it in items:
        name = LEAVE_SUFFIX.sub("", str(it.get("personName") or "").strip()).strip()
        t = str(it.get("clockingTime") or "").strip()
        if not name or len(t) < 10:
            continue
        day = t[:10]
        if not DATE_RE.match(day) or not (pull_begin <= day <= pull_end):
            continue
        if (name, day) in seen:
            continue
        seen.add((name, day))
        team = str(it.get("teamName") or "").strip()
        rec = records.setdefault(name, {"name": name, "dates": set(), "teams": {}})
        rec["dates"].add(day)
        rec["teams"][team] = rec["teams"].get(team, 0) + 1

    # 花名册登记为「其它/其他」视为未明确工种：先按班组反推，反推无效仍保留原登记
    GENERIC_GONGS = {"其它", "其他", "其它工", "其他工"}

    def resolve_gong(name, team):
        g = gong_by_nt.get(name + "|" + team) or ""
        src = "花名册登记工种（姓名+班组）"
        if not g or g in GENERIC_GONGS:
            cands = [x for x in (gong_by_name.get(name) or [])
                     if x and x not in GENERIC_GONGS]
            if cands:
                g = cands[0]
                src = "花名册登记工种（按姓名匹配）"
        generic = g in GENERIC_GONGS
        if g and not generic:
            # 花名册工种名先按参考文件别名表归一，再匹配单价表
            cg, hit = canonical_gong(g, price, alias)
            if cg != g:
                src += "·按别名归一"
            if not hit:
                return cg, src, "工种名未匹配行情单价表"
            return cg, src, ""
        # 花名册为「其它」或空 → 班组名反推 → 参考文件工种说明唯一命中推断
        mapped = team_to_gong(team) or ""
        via_ref = False
        if not mapped:
            mapped = infer_gong_by_reference(team, ref_rows, price)
            via_ref = bool(mapped)
        cg, hit = canonical_gong(mapped, price, alias)
        if cg and hit:
            src = ("对照工种说明反推" if via_ref else "按班组名称反推") + \
                  ("（花名册登记：其它）" if generic else "")
            return cg, src, ""
        if generic:
            # 班组与参考文件都推不出来 → 保持花名册原登记「其它」，照常计价
            return g, "花名册登记工种（其它，班组无法反推）", (
                "工种名未匹配行情单价表" if g not in price else "")
        return "", src, "花名册缺工种且班组无法反推"

    persons, pending, excluded = [], [], []
    by_gong = {}
    sum_week_days = sum_month_days = 0.0
    est_week = est_month = 0.0
    month_workers = set()
    unmatched = {"gong": "工种待复核", "workers": 0, "days": 0.0,
                 "unit_price": 0.0, "est": 0.0}

    for name, rec in sorted(records.items()):
        team = max(rec["teams"].items(), key=lambda kv: kv[1])[0] if rec["teams"] else ""
        reason = DR._non_labour_reason(name, team, labour_type)
        if reason:
            excluded.append({"name": name, "team": team, "reason": reason})
            continue
        week_dates = sorted(d for d in rec["dates"] if week_begin <= d <= week_end)
        month_dates = sorted(d for d in rec["dates"] if month_start <= d <= month_end)
        wdays, mdays = len(week_dates), len(month_dates)
        if not wdays and not mdays:
            continue
        gong, gong_source, miss = resolve_gong(name, team)
        unit = (price[gong][0] + price[gong][1]) / 2 if (gong in price) else 0.0
        ew, em = unit * wdays, unit * mdays
        prof = profiles.get(name, {})
        persons.append({"name": name, "team": team, "gong": gong,
                        "week_days": wdays, "month_days": mdays,
                        "unit_price": round(unit, 2), "est_week": round(ew, 2),
                        "est_month": round(em, 2), "gong_source": gong_source,
                        "note": miss,
                        "id_card": prof.get("id_card", ""),
                        "phone": prof.get("phone", ""),
                        "position": prof.get("position", ""),
                        "roster_gong": prof.get("roster_gong", ""),
                        "entry_date": prof.get("entry_date", ""),
                        "week_dates": "、".join(d[5:] for d in week_dates),
                        "month_dates": "、".join(d[5:] for d in month_dates)})
        est_week += ew
        est_month += em
        sum_week_days += wdays
        sum_month_days += mdays
        if mdays:
            month_workers.add(name)
        if wdays:
            if unit > 0:
                row = by_gong.setdefault(gong, {"gong": gong, "workers": 0, "days": 0.0,
                                                "unit_price": round(unit, 2), "est": 0.0})
                row["workers"] += 1
                row["days"] += wdays
                row["est"] += ew
            else:
                unmatched["workers"] += 1
                unmatched["days"] += wdays
            if miss or not gong:
                pending.append({"name": name, "team": team,
                                "reason": miss or "花名册缺工种且班组无法反推"})

    gong_rows = sorted(by_gong.values(), key=lambda r: (-r["est"], r["gong"]))
    if unmatched["workers"]:
        gong_rows.append(unmatched)
    for r in gong_rows:
        r["days"] = float(r["days"])
        r["est"] = round(r["est"], 2)

    workers = sum(r["workers"] for r in gong_rows)
    summary = {
        "workers": workers,
        "week_days": float(sum_week_days),
        "est_week": round(est_week, 2),
        "month_workers": len(month_workers),
        "month_days": float(sum_month_days),
        "est_month": round(est_month, 2),
        "gong_count": len(by_gong),
        "excluded_count": len(excluded),
        "pending_count": len(pending),
        "att_records": len(items),
        "att_person_days": len(seen),
        "price_gong_count": len(price),
    }

    platform_on_job = None
    if cross_check:
        try:
            comp = ds.compliance() or {}
            platform_on_job = (comp.get("metrics") or {}).get("onJobNum")
        except Exception:
            platform_on_job = None

    gong_list = "、".join(f"{r['gong']}{r['workers']}人" for r in gong_rows if r["workers"])
    message = (
        f"上周（{_cn(week_begin)}-{_cn(week_end)}），用工{workers}人，"
        f"各工种人数列表：{gong_list}（见附件：工种人数清单），"
        f"预估产生人工费{est_week:,.2f}元，"
        f"本月（{_d(week_end).month}月）已累计预估产生人工费{est_month:,.2f}元。"
    )
    notes = [
        "预估单价 = （工种行情下限 + 上限）÷ 2，来源《工种单价预估范围》，与月报次月预估同一口径。",
        "考勤天数按平台实名制打卡流水以「姓名 × 日期」去重计天，与工资判定 / 日报口径一致。",
        "用工人数为报告周内有打卡记录的劳务人员按姓名去重；管理、监理等非劳务岗位已排除。",
        "本月累计区间为本月 1 日至报告周周日，跨月周只计落在本月的日期。",
        "工种首先取花名册登记；登记为「其它」者按所在班组名称反推，班组也无法反推时保留花名册原登记「其它」并按其行情单价计价。",
        "工种判定对照《工种别名映射》归一名称、以《工种单价预估范围》为单价锚；班组反推不命中时，再依该表工种说明做唯一命中推断。",
        "缺工种或工种名未匹配行情单价表者不计入预估金额，单列待复核清单。",
        f"取数区间 {pull_begin} ~ {pull_end}，打卡流水 {len(items)} 条、去重人日 {len(seen)} 条。",
        "平台在岗人数快照仅作交叉校验，不参与计算。",
    ]
    return {
        "meta": {"week_begin": week_begin, "week_end": week_end,
                 "month_start": month_start, "month_end": month_end,
                 "pull_begin": pull_begin, "pull_end": pull_end,
                 "run_date": run_date, "month": _d(week_end).month,
                 "project_id": getattr(ds, "project_id", "")},
        "summary": summary,
        "by_gong": gong_rows,
        "persons": persons,
        "pending": pending,
        "excluded": excluded,
        "cross_check": {"platform_on_job_num": platform_on_job},
        "message": message,
        "notes": notes,
    }


def _cache_dir(ds):
    """缓存目录固定落在工作空间 qxb_cache/，随项目盘。"""
    base = os.path.abspath(ds.data or ".")
    return os.path.join(base, "qxb_cache")


# ----------------------------- Word 渲染（GB 版式） -----------------------------

def _week_cover(G, DR, cfg, title, week_begin, week_end, run_date):
    company = cfg.get("公司名称") or DEFAULT_CONFIG["公司名称"]
    b = [G.para("", line=400, after=0)]
    b.append(G.para(G.run(company, font=G.F_SONG, sz=G.SZ_S3, color=G.C_BLACK, spacing=60),
                    jc="center", after=200, line=400))
    lines = DR._wrap_smart(title, 28)
    for i, ln in enumerate(lines):
        b.append(G.para(G.run(ln, font=G.F_HEI, sz=30, bold=False, color=G.C_BLACK),
                        jc="center", after=(40 if i < len(lines) - 1 else 200), line=500))
    b.append(G.para("", after=180, line=140,
                    pbdr=f'<w:pBdr><w:bottom w:val="single" w:sz="18" w:space="6" '
                         f'w:color="{G.C_RED}"/></w:pBdr>'))
    b.append(G.para(G.run("劳资管理周报", font=G.F_HEI, sz=G.SZ_Y1, bold=False,
                          color=G.C_BLACK, spacing=120),
                    jc="center", after=280, line=720))
    b.append(G.para(G.run(f"报告期　{_cn(week_begin)}—{_cn(week_end)}",
                          font=G.F_SONG, sz=G.SZ_S3, color=G.C_BLACK),
                    jc="center", after=360, line=400))
    info = [("项目编号", cfg.get("项目编号") or "—"),
            ("劳资专管员", cfg.get("劳资专管员") or "—"),
            ("统计口径", "实名制考勤 + 工种行情单价预估"),
            ("数据来源", "贵州省建筑工人管理服务信息平台")]
    wc = [1600, 4600]
    rows = ""
    for k, v in info:
        rows += G.trow([k, v], wc, jcs=["right", "left"],
                       colors=[G.C_GRAY, G.C_BLACK], sz=24)
    b.append(G.table(rows, wc, cell_mar=(40, 40, 40, 40), borders=False))
    b.append(G.para("", line=520, after=0) * 8)
    b.append(G.para(G.run("编制单位　" + company, font=G.F_SONG, sz=G.SZ_S4, color=G.C_BLACK),
                    jc="center", after=80, line=400))
    b.append(G.para(G.run(_cn(run_date), font=G.F_SONG, sz=G.SZ_S4, color=G.C_BLACK),
                    jc="center", line=400))
    return "".join(b)


def build_gb_body(G, DR, cfg, title, data, company):
    m, s, gong_rows = data["meta"], data["summary"], data["by_gong"]
    b = [_week_cover(G, DR, cfg, title, m["week_begin"], m["week_end"], m["run_date"])]

    b.append(G.h1("一", "上周用工与人工费预估", page_break=True))
    b.append(G.body(f"报告期为{_cn(m['week_begin'])}至{_cn(m['week_end'])}。"
                    f"本周共有劳务人员{s['workers']}人参与实名制打卡，"
                    f"合计考勤{s['week_days']:.0f}工日，"
                    f"按各工种行情单价中值测算，预估产生人工费{s['est_week']:,.2f}元。"))
    b.append(G.tcap("表1　上周关键指标"))
    w1 = [4200, 4644]
    rows1 = "".join(G.trow([k, v], w1, jcs=["left", "right"]) for k, v in (
        ("报告期", f"{_cn(m['week_begin'])}—{_cn(m['week_end'])}"),
        ("用工人数", f"{s['workers']} 人"),
        ("考勤总天数", f"{s['week_days']:.0f} 工日"),
        ("涉及工种", f"{s['gong_count']} 个"),
        ("上周预估人工费", f"{s['est_week']:,.2f} 元"),
        (f"本月（{m['month']}月）已累计预估人工费", f"{s['est_month']:,.2f} 元"),
    ))
    b.append(G.table(G.thead(["指标", "数值"], w1) + rows1, w1))
    b.append(G.tbl_spacer())

    b.append(G.tcap("表2　各工种用工情况"))
    w2 = [1900, 1200, 1500, 1500, 2744]
    lines = G.thead(["工种", "用工人数", "考勤总天数", "预估单价", "预估人工费"], w2)
    for r in gong_rows:
        lines += G.trow([r["gong"], f"{r['workers']}人", f"{r['days']:.0f}工日",
                         f"{r['unit_price']:,.2f}元" if r["unit_price"] else "—",
                         f"{r['est']:,.2f}元"], w2)
    lines += G.trow(["合计", f"{s['workers']}人", f"{s['week_days']:.0f}工日",
                     "—", f"{s['est_week']:,.2f}元"], w2,
                    fills=[G.C_HEAD_FILL] * 5)
    b.append(G.table(lines, w2))
    if s["pending_count"]:
        b.append(G.tnote(f"注：{s['pending_count']}人因工种缺失或工种名未匹配行情单价表，"
                         "其人数与考勤天数已计入合计，人工费未计入，详见第三章待复核清单。"))
    else:
        b.append(G.tnote("注：预估单价取《工种单价预估范围》各工种区间中值，实际发放以劳动合同约定单价为准。"))

    b.append(G.h1("二", "本月累计预估人工费", page_break=True))
    b.append(G.body(f"本月（{m['month']}月）自1日起至{_cn(m['month_end'])}，"
                    f"累计有劳务人员{s['month_workers']}人参与实名制打卡，"
                    f"合计考勤{s['month_days']:.0f}工日，"
                    f"按同一口径测算，本月已累计预估产生人工费{s['est_month']:,.2f}元。"
                    f"其中上周预估{s['est_week']:,.2f}元。"))
    b.append(G.tcap("表3　本月累计预估人工费"))
    rows3 = "".join(G.trow([k, v], w1, jcs=["left", "right"]) for k, v in (
        ("累计区间", f"{_cn(m['month_start'])}—{_cn(m['month_end'])}"),
        ("已计费人数", f"{s['month_workers']} 人"),
        ("累计考勤天数", f"{s['month_days']:.0f} 工日"),
        ("本月已累计预估人工费", f"{s['est_month']:,.2f} 元"),
    ))
    b.append(G.table(G.thead(["指标", "数值"], w1) + rows3, w1))
    b.append(G.tnote("注：本月累计与上周预估取自同一次平台打卡流水，按日期切分，口径一致、可加总核对。"))
    b.append(G.tbl_spacer())

    b.append(G.h1("三", "数据口径与待复核"))
    b.append(G.h2("（一）统计口径"))
    for n in data["notes"][:7]:
        b.append(G.body(n))
    b.append(G.h2("（二）待复核清单"))
    if data["pending"]:
        w3 = [700, 2200, 2600, 3344]
        shown = data["pending"][:40]
        rows4 = "".join(
            G.trow([str(i + 1), p["name"], p["team"] or "—", p["reason"]], w3,
                   jcs=["center", "center", "center", "left"], sz=G.SZ_TBL_D)
            for i, p in enumerate(shown))
        b.append(G.table(G.thead(["序号", "姓名", "班组", "待复核原因"], w3) + rows4, w3))
        if len(data["pending"]) > len(shown):
            b.append(G.tnote(f"注：共{len(data['pending'])}人待复核，本表列前{len(shown)}人，"
                             "完整名单见附件《工种人数清单》逐人明细。"))
    else:
        b.append(G.body("本周无工种缺失或单价未匹配人员，全部在岗人员均已纳入人工费测算。"))
    b.append(G.body(f"另有{s['excluded_count']}名管理、监理等非劳务岗位人员按口径排除，不计入用工人数与人工费。"))
    b.append(G.body("本数按行情单价粗估，仅用于资金体量参考，不作为工资结算依据。"))
    b.append(G.blank(1))
    b.append(G.para(G.run("编制单位　" + (company or ""), font=G.F_SONG,
                          sz=G.SZ_S4, color=G.C_BLACK), jc="right", line=400))
    b.append(G.para(G.run(_cn(m["run_date"]), font=G.F_SONG, sz=G.SZ_S4,
                          color=G.C_BLACK), jc="right", line=400))
    return "".join(b)


# ----------------------------- Excel 附件 -----------------------------

def write_attach(path, cfg, data, title=""):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    m, s = data["meta"], data["summary"]
    period = f"{_cn(m['week_begin'])}-{_cn(m['week_end'])}"
    wb = Workbook()
    thin = Side(style="thin", color="999999")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_fill = PatternFill("solid", fgColor="D9D9D9")

    def setup(ws, title, note, headers, widths):
        n = len(headers)
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n)
        c = ws.cell(1, 1, title)
        c.font = Font(name="黑体", size=14)
        c.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 28
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=n)
        c2 = ws.cell(2, 1, note)
        c2.font = Font(name="宋体", size=9, color="595959")
        c2.alignment = Alignment(horizontal="left", vertical="center")
        for i, h in enumerate(headers, 1):
            c3 = ws.cell(3, i, h)
            c3.font = Font(name="黑体", size=10)
            c3.fill = head_fill
            c3.alignment = Alignment(horizontal="center", vertical="center")
            c3.border = border
            ws.column_dimensions[get_column_letter(i)].width = widths[i - 1]
        ws.freeze_panes = "A4"

    def put(ws, r, values, bold=False, money_cols=()):
        for i, v in enumerate(values, 1):
            c = ws.cell(r, i, v)
            c.font = Font(name="宋体", size=10, bold=bold)
            c.border = border
            c.alignment = Alignment(horizontal=("right" if isinstance(v, (int, float)) else "center"),
                                    vertical="center")
            if i in money_cols and isinstance(v, (int, float)):
                c.number_format = "#,##0.00"

    # 主表 = 人员详细信息（附件给出去的就是逐人明细，打开即见）
    ws = wb.active
    ws.title = "人员详细信息"
    setup(ws, f"{title or cfg.get('项目全称') or cfg.get('project_name') or '项目'}　人员详细信息（{period}）",
          f"用工{s['workers']}人 / 上周考勤{s['week_days']:.0f}工日 / 上周预估人工费{s['est_week']:,.2f}元；"
          f"证件号与联系电话已脱敏；口径：实名制打卡流水按姓名×日期去重、工种行情区间中价测算",
          ["序号", "姓名", "证件号(掩码)", "联系电话(掩码)", "班组", "岗位",
           "花名册登记工种", "核定工种", "工种来源", "进场日期",
           "上周考勤天数", "上周打卡日期", "本月累计考勤天数",
           "预估单价(元/工日)", "上周预估工资(元)", "本月累计预估工资(元)", "备注"],
          [7, 12, 22, 16, 18, 14, 18, 16, 32, 14, 14, 34, 16, 20, 20, 22, 24])
    r = 4
    for i, p in enumerate(data["persons"], 1):
        put(ws, r, [i, p["name"], p.get("id_card") or "—", p.get("phone") or "—",
                    p["team"] or "—", p.get("position") or "—",
                    p.get("roster_gong") or "—", p["gong"] or "待复核",
                    p["gong_source"], p.get("entry_date") or "—",
                    p["week_days"], p.get("week_dates") or "—",
                    p["month_days"], p["unit_price"], p["est_week"], p["est_month"],
                    p["note"] or "—"], money_cols=(14, 15, 16))
        r += 1
    put(ws, r, ["合计", f"{s['workers']}人", "—", "—", "—", "—", "—", "—", "—", "—",
                s["week_days"], "—", s["month_days"], "—",
                s["est_week"], s["est_month"], "—"],
        bold=True, money_cols=(15, 16))
    ws.cell(r, 11).number_format = "0"
    ws.cell(r, 13).number_format = "0"
    ws.auto_filter.ref = f"A3:Q{r - 1}"

    # 附表 = 工种汇总（保留供核对，不占主表位置）
    ws2 = wb.create_sheet("工种汇总")
    setup(ws2, f"各工种用工人数与预估人工费汇总（{period}）",
          f"本月（{m['month']}月）1日至{_cn(m['month_end'])}已累计预估人工费{s['est_month']:,.2f}元",
          ["工种", "用工人数", "考勤总天数", "预估单价(元/工日)", "预估人工费(元)"],
          [22, 14, 16, 20, 20])
    rr = 4
    for row in data["by_gong"]:
        put(ws2, rr, [row["gong"], row["workers"], row["days"],
                      row["unit_price"], row["est"]], money_cols=(4, 5))
        rr += 1
    put(ws2, rr, ["合计", s["workers"], s["week_days"], "—", s["est_week"]],
        bold=True, money_cols=(5,))
    ws2.cell(rr, 3).number_format = "0"
    ws2.auto_filter.ref = f"A3:E{rr - 1}"

    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    wb.save(path)


# ----------------------------- 主流程 -----------------------------

def main():
    ap = argparse.ArgumentParser(description="劳资周报生成（GB/T 9704 版式 + 工种人数清单附件）")
    ap.add_argument("--week", default=None, help="报告周 YYYYMMDD-YYYYMMDD（缺省=上一个完整自然周）")
    ap.add_argument("--run-date", default=None, help="模拟运行日 YYYYMMDD（回溯/测试用）")
    ap.add_argument("--project-name", default=None, help="qxb 项目名（多项目必填）")
    ap.add_argument("--project-id", default=None, help="qxb 项目 ID（显式覆盖）")
    ap.add_argument("--data", default=".", help="工作空间根目录（单价表 / 缓存 / 缺省输出目录）")
    ap.add_argument("--config", default=os.path.join(SKILL_DIR, "scripts", "report_config.json"))
    ap.add_argument("--out", default=None, help="周报 docx 路径")
    ap.add_argument("--attach", default=None, help="工种人数清单 xlsx 路径")
    ap.add_argument("--message-out", default=None, help="消息文本 txt 路径")
    ap.add_argument("--json", dest="json_out", default=None, help="结构化 JSON 路径")
    ap.add_argument("--fill-from", default=None, help="复用首轮 JSON 重出（零 MCP 调用）")
    ap.add_argument("--refresh", action="store_true", help="忽略区间流水缓存，强制重拉")
    ap.add_argument("--no-cross-check", action="store_true", help="跳过平台在岗快照交叉校验")
    args = ap.parse_args()

    G, DR = _load_reused_modules()
    cfg = load_config(args.config)
    base = cfg.get("输出目录") or os.path.abspath(args.data or ".")

    if args.fill_from:
        with open(args.fill_from, encoding="utf-8") as f:
            payload = json.load(f)
        cfg = payload.get("config", cfg)
        title = payload.get("title", cfg.get("项目全称") or cfg.get("project_name") or "")
        data = payload["data"]
        # 未提供 --data / --out 时，重出产物默认落在 JSON 同目录（避免落到当前目录去）
        if not cfg.get("输出目录") and args.data == ".":
            base = os.path.dirname(os.path.abspath(args.fill_from))
        print(f"[ok] 复用 JSON：{args.fill_from}（零 MCP 调用）")
    else:
        wk = resolve_week(args.week, args.run_date)
        print(f"[info] 报告周 {wk[0]} ~ {wk[1]}；本月累计 {wk[2]} ~ {wk[3]}；"
              f"取数区间 {wk[4]} ~ {wk[5]}")
        ds = _get_datasource(cfg, args.project_name, args.project_id, args.data)
        try:
            meta = ds.project_meta() or {}
        except Exception:
            meta = {}
        title = (str(meta.get("项目名称") or "").strip()
                 or str(cfg.get("项目全称") or "").strip()
                 or (args.project_name or cfg.get("project_name") or "").strip())
        labour = str(meta.get("劳资专管员") or "").strip() or str(cfg.get("劳资专管员") or "").strip()
        cfg["劳资专管员"] = labour
        if not cfg.get("项目简称"):
            cfg["项目简称"] = DR._short_name(title, cfg)
        data = build_dataset(ds, DR, cfg, wk,
                             cross_check=not args.no_cross_check, refresh=args.refresh)
        payload = {"title": title, "config": cfg, "data": data}
        jpath = args.json_out or os.path.join(base, f"周报数据_{_n8(wk[0])}-{_n8(wk[1])}.json")
        os.makedirs(os.path.dirname(os.path.abspath(jpath)) or ".", exist_ok=True)
        with open(jpath, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"[ok] 数据 JSON：{jpath}")

    m = data["meta"]
    tag = f"{_n8(m['week_begin'])}-{_n8(m['week_end'])}"
    out = _writable_path(args.out or os.path.join(base, f"周报_{tag}.docx"))
    attach = _writable_path(args.attach or os.path.join(base, f"工种人数清单_{tag}.xlsx"))
    mpath = _writable_path(args.message_out or os.path.join(base, f"周报消息_{tag}.txt"))

    short = cfg.get("项目简称") or DR._short_name(title, cfg)
    company = cfg.get("公司名称") or DEFAULT_CONFIG["公司名称"]
    G.write_docx(out, build_gb_body(G, DR, cfg, title, data, company),
                 header_text=f"{short}　劳资管理周报",
                 footer_right=f"数据支持：{company}")
    print(f"[ok] 周报已生成：{out}")
    write_attach(attach, cfg, data, title)
    print(f"[ok] 附件已生成：{attach}")
    os.makedirs(os.path.dirname(os.path.abspath(mpath)) or ".", exist_ok=True)
    with open(mpath, "w", encoding="utf-8") as f:
        f.write(data["message"])
    print(f"[ok] 消息文本：{mpath}")
    print("\n[message] " + data["message"])


if __name__ == "__main__":
    main()
