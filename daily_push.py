# -*- coding: utf-8 -*-
"""
每日邮件共用模块（GitHub 定时唤醒 Streamlit Web，周一至周五北京时间 8:00 与 20:00；
本地也可手动兜底发送；同一时段已发则跳过，早晚互不影响）
流程：全市场筛选 -> 扣费回测 -> 舆情排雷 -> 本金+收益自动定只数 -> 分配本金 -> QQ邮箱推送
邮件同时输出 HTML（卡片排版）与纯文本（兜底）两个版本
"""
import datetime as _datetime
import json
import os
import sys
from pathlib import Path

from push_state import (_already_sent, _mark_sent_today, _sent_slots, _slot,
                        _today)


def _now_hm() -> str:
    """北京时间的时分。同一天可能推送多次（手动重发/冗余触发），web 复盘靠它分批显示。"""
    return (_datetime.datetime.now(_datetime.timezone.utc)
            + _datetime.timedelta(hours=8)).strftime("%H:%M")


def _append_log(rec) -> None:
    """追加推送记录。列结构可能变化（新增「推送时间」），整表重写避免追加时列错位。
    注：pandas / LOG_FILE 在本文件稍后导入，这里不加类型注解以免定义期求值报错。"""
    old = None
    if LOG_FILE.exists():
        try:
            old = pd.read_csv(LOG_FILE, dtype={"代码": str})
        except Exception:
            old = None
    out = pd.concat([old, rec], ignore_index=True) if old is not None else rec
    if "推送时间" in out.columns:                 # 旧记录没有该列 → 补空，避免复盘分批时出现 NaN
        out["推送时间"] = out["推送时间"].fillna("")
    out.to_csv(LOG_FILE, index=False, encoding="utf-8-sig")


# 判重必须在 import app 之前：app 会连带加载 akshare 等重依赖，白等约 2 分钟
# （PUSH_FORCE=1 表示手动触发 / cron-job.org 兜底，强制发送，便于测试和补发）
if __name__ == "__main__" and os.environ.get("PUSH_FORCE") != "1" and _already_sent():
    print(f"今日 {_slot()} 时段已推送过，跳过本次冗余触发")
    sys.exit(0)

import smtplib                                                  # noqa: E402
from email.header import Header                                 # noqa: E402
from email.mime.multipart import MIMEMultipart                  # noqa: E402
from email.mime.text import MIMEText                            # noqa: E402

import pandas as pd                                             # noqa: E402

import screen_service as app  # 复用选股引擎（无 Streamlit 依赖）  # noqa: E402


# 本金（元）：与 web 端共用 screen_service.load_settings()，优先级 推荐设置.json > 环境变量 CAPITAL，
# 网页改本金后第二天邮件自动按新本金计算，不再在邮件端写死。
CAPITAL = app.load_settings()["capital"]
TO_ADDR = os.environ["QQ_EMAIL"]                        # 收件邮箱（与发件邮箱相同）
AUTH_CODE = os.environ["QQ_AUTH_CODE"]                  # QQ邮箱SMTP授权码（Web Secrets 或本地环境变量）
LOG_FILE = Path(__file__).parent / "推送记录.csv"       # 推送留档，供周末复盘用
IC_GATE = app.IC_GATE                                 # 训练期组合IC低于此值则今日空仓（信号太弱）


# ---------- 版本号：与 app.py 的 APP_VERSION 保持同步 ----------
APP_VERSION = "v1.71"   # 与 app.py 同步（v1.71 P0修复web异动/封板告警列表推导式未定义c致NameError,邮件端无此bug;前版 v1.70 加封板状态标注=纯展示,快照算涨停价标🔴封板封死买不到/🟠开板回封/🔴炸板回落派发嫌疑/—未触板,邮件文本版+HTML版渲染醒目告警,与web共用screen_service.limit_up_status一处同步,配置「选股模式→封板状态标注」默认开可关,无法区分派发vs真出货;不参与选股/打分/剔除。前版 v1.69 加股票异动警示标注列=纯展示,近3日个股涨幅−沪深300≥20%标🔴异动/≥30%严重/≤-20%🔵急跌,邮件文本版+HTML版渲染醒目告警,不参与选股/打分/剔除;与web共用screen_service.abnormal_move_alert一处同步,配置「选股模式→异动警示」默认开可关。前版 v1.68 按视频完整量价知识重做四象限筛子=位置决定性质六条规则,撤销v1.67无位置误杀低位吸筹票的bug,判定移到verify有历史K线阶段,web与邮件共用screen_service一处,配置「选股模式→量价四象限」默认开可关;全样本验证改善极小不承诺提高胜率。前版 v1.67 放量滞涨量能排除筛子=放量但收盘位置低的票在screen_service初筛剔除,web与邮件共用一处自动同步,配置「选股模式→放量滞涨过滤」默认开可关;全样本验证改善极小不承诺提高胜率。前版 v1.66 选股逻辑改强势票模式:候选池按涨幅排序(经app.STRONG_MODE开关),初筛/打分/门控的强势模式逻辑在screen_service与app.py,邮件端只改候选池排序一行、与web同口径。设配置选股模式/强势票=false回退v1.65。涨停封板买不到的事实不变、不承诺次日盈利。前版 v1.65 标题图标加细边框并与标题同排垂直居中=web端纯展示,numpy迷你图转PNG data URL内联带框HTML,flex对齐标题,邮件端零改动。前版 v1.64 标题曲线改回左上角迷你动态图标=web端纯展示,numpy小图标无坐标轴数据变则图变,撤掉plotly整行大图,邮件端零改动。前版 v1.63 标题曲线加专业坐标轴+删右边曲线=web端纯展示,plotly画带x/y坐标净值图替代numpy图,邮件端零改动。前版 v1.62 标题净值图标替代emoji、v1.61 标题区累计净值曲线=web端纯展示功能首屏自动加载,邮件端零改动。前版 v1.60 取长补短:①复盘表加超额%列(净收益−同期沪深300,纯展示);②行业硬分散(买入方案每行业最多1只,screen_service.dedup_by_industry在best_plan去重,配置strategy_config.json每行业最多1只默认开,web与邮件都走best_plan自动同步)。全样本验证降波动6.5%收益不变,研究脚本research_industry_diversification.py留档。策略打分/排序/候选池/选股主流程零改动。前版v1.59 复盘区外盘背景注脚=web端纯展示,只放复盘区做事后解释,不进打分/邮件;邮件端零改动。前版v1.58 题材冲刺开关=web端纯展示功能,默认关闭,不进邮件/不参与主打分;邮件端零改动。前版v1.57 早班cron提前4小时=北京04:00触发(UTC前一日20:00,0-4)/预热03:30,晚班不变;只改.github/workflows/daily_push.yml的schedule,本模块发信逻辑零改动。前版v1.56 周末云端流水线:weekend.yml周六周日09:00跑weekend_pipeline.py的train(重训模型)+predict(选股写周末预测存档.csv,archive=False不污染台账/不发邮件);本模块_ collect被周末predict复用,无需改动。前版v1.55 减持窗口90→60天,邮件端经reduce_label_impl默认参数自动同步,30天🔴分层不变;纯展示不改发信。前版v1.54 实盘台账改股票×交易日口径、新增T+1隔夜收益;v1.53 邮件也显示减持:build_plan_items批量查减持+文本/HTML两版渲染🔴新减持,失败降级—）


FONT = "-apple-system,'PingFang SC','Microsoft YaHei',Arial,sans-serif"


def build_plan_items(plan: pd.DataFrame, ranked: pd.DataFrame, capital: float) -> tuple:
    """把 best_plan 的买入方案与 ranked 的回测/行情字段合并成渲染用列表，并算组合层指标。
    web 端点选股发邮件与 Actions 定时推送共用本函数，避免两边字段不一致。"""
    src_map = {str(s["代码"]).zfill(6): s for _, s in ranked.iterrows()}

    def _num(code: str, key: str, default=0.0) -> float:
        try:
            v = src_map[code][key]
            return default if pd.isna(v) else float(v)
        except Exception:
            return default

    # 股东减持标签（纯展示，与 web 端口径一致）：一次批量查入选股近60天减持，
    # v1.55 窗口90→60天(与web同函数默认参数,改screen_service一处两端同步)；
    # 累计比例按60天；最新公告≤30天标🔴新减持。失败降级"—"，绝不影响发邮件。
    try:
        reduce_map = app.reduce_label_impl([str(p["代码"]).zfill(6) for _, p in plan.iterrows()])
    except Exception:
        reduce_map = {}
    _new_cutoff = (_datetime.date.today() - _datetime.timedelta(days=30)).isoformat()

    def _reduce_tag(code: str) -> str:
        d = reduce_map.get(str(code).zfill(6))
        if not d or d.get("n", 0) == 0:
            return "—"
        tag = f"减持{d['ratio']:.2f}%·{d['n']}笔"
        if str(d.get("last_date", ""))[:10] >= _new_cutoff:
            return f"🔴新减持 {tag}"
        return tag

    items = []
    for _, p in plan.iterrows():
        code = str(p["代码"]).zfill(6)
        invest = float(p["投入(含佣金)"])
        est_win = float(p["预计盈利(元)"])
        est_loss = float(p["预计亏损(元)"])           # 已是负数
        items.append({
            "名称": p["名称"], "代码": code, "现价": float(p["现价"]),
            "股数": int(p["买入股数"]), "投入": invest,
            "仓位占比": invest / capital * 100 if capital else 0.0,
            "股东减持": _reduce_tag(code),      # v1.53 纯展示标签
            "盈利概率": float(p["盈利概率"]),
            "止损": float(p["止损价(买入价×0.95)"]),
            "止盈": float(p["止盈参考(买入价×1.10)"]),
            "今日涨跌": _num(code, "今日涨跌"),
            "量比": _num(code, "量比"),
            # v1.69 异动警示（纯展示）：从 ranked 读，不参与选股/排序，与 web 同口径
            "3日偏离%": _num(code, "3日偏离%", default=float("nan")),
            "异动警示": str(src_map.get(code, {}).get("异动警示", "—") or "—"),
            # v1.70 封板状态（纯展示）：从 ranked 读，不参与选股/排序，与 web 同口径
            "封板状态": str(src_map.get(code, {}).get("封板状态", "—") or "—"),
            "封板依据": str(src_map.get(code, {}).get("封板依据", "") or ""),
            "行业": str(src_map.get(code, {}).get("行业", "") or ""),
            "回测收益": _num(code, "扣费总收益"),
            "回测胜率": _num(code, "胜率"),
            "最大回撤": _num(code, "最大回撤"),
            "交易次数": int(_num(code, "交易次数")),
            "预计盈利": est_win,
            "预计亏损": est_loss,
            "盈亏比": est_win / abs(est_loss) if est_loss else 0.0,
        })
    metrics = {
        "exp_win": sum(i["预计盈利"] for i in items),      # 全部止盈最好情形
        "exp_loss": sum(i["预计亏损"] for i in items),     # 全部止损最坏情形
        "exp_pnl": sum(i["盈利概率"] / 100 * i["预计盈利"] + (1 - i["盈利概率"] / 100) * i["预计亏损"]
                       for i in items),                    # 按胜率加权
        "max_drawdown": min([i["最大回撤"] for i in items], default=0.0),
    }
    return items, metrics


def build_review(rv: pd.DataFrame) -> dict | None:
    """把 review_impl 的结果整理成渲染用的复盘摘要（web 端与 Actions 端共用）"""
    if rv is None or len(rv) == 0:
        return None
    done = rv[rv["_done"]]                   # 只统计已出结果的（止盈/止损/到期）
    if len(done) == 0:
        return None
    wins = int((done["_盈亏额"] > 0).sum())   # 按实际到手净额判胜（扣费后），与win_n口径一致
    _win, _loss = done[done["_盈亏额"] > 0], done[done["_盈亏额"] < 0]
    _hold = rv[~rv["_done"]]
    _nb = int(rv["_batch"].nunique()) if "_batch" in rv.columns else 0
    r = {
        "done": int(len(done)),
        "winrate": float(wins / len(done) * 100),
        "pnl": float(done["_盈亏额"].sum()),
        "win_n": int(len(_win)), "win_amt": float(_win["_盈亏额"].sum()),
        "loss_n": int(len(_loss)), "loss_amt": float(_loss["_盈亏额"].sum()),
        "holding": int(len(_hold)), "holding_pnl": float(_hold["_盈亏额"].sum()),
        "total": int(len(rv)), "batches": _nb,
        "avg_per_batch": float(len(rv) / _nb) if _nb else 0.0,
        "bench": None,
        "excess": None,
        "rows": [],
        "conclusion": "",
    }
    if "同期沪深300%" in done.columns:
        d2 = done.dropna(subset=["同期沪深300%"])
        if len(d2) > 0:                # 基准对比：跑赢大盘才算真赚
            r["bench"] = float(d2["同期沪深300%"].mean())
            r["excess"] = float((d2["盈亏%"] - d2["同期沪深300%"]).mean())
    for _, r2 in rv.head(5).iterrows():  # 最多列最近5条明细
        r["rows"].append({
            "日期": str(r2["日期"]), "名称": r2["名称"],
            "推荐价": float(r2["推荐价"]), "现价": float(r2["现价"]),
            "股数": int(float(r2.get("股数", 0) or 0)),
            "结果": r2["结果"], "盈亏%": float(r2["盈亏%"]),
            "盈亏额": float(r2["_盈亏额"]),
            "当时盈利概率": str(r2.get("当时盈利概率", "—")),
        })
    try:
        r["conclusion"] = app.review_conclusion(rv)
    except Exception:
        pass
    return r


# ========== 数据收集：跑完整选股流程，产出渲染用的数据结构 ==========
def build_last_batch(rv: pd.DataFrame) -> dict | None:
    """上一次推送（今天之前的最近一批）的逐只表现：赚了还是亏了、赚亏多少钱。
    邮件里放在今日推荐之前，一眼看到上一批的成绩。"""
    if rv is None or len(rv) == 0:
        return None
    prev = rv[rv["日期"].astype(str) < _today()]
    if len(prev) == 0:
        return None
    day = str(prev["日期"].astype(str).max())
    g = prev[prev["日期"].astype(str) == day]
    tms = sorted(t for t in (g["推送时间"].unique() if "推送时间" in g.columns else []) if t)
    if tms:                                  # 同一天推送多批，取最晚那批
        g = g[g["推送时间"] == tms[-1]]
    rows = [{"名称": str(x["名称"]), "推荐价": float(x["推荐价"]), "现价": float(x["现价"]),
             "股数": int(float(x.get("股数", 0) or 0)),
             "盈亏%": float(x["盈亏%"]), "盈亏额": float(x["_盈亏额"]), "结果": str(x["结果"]),
             # v1.47 当时盈利概率：旧批次无留档显示"—"，不编造
             "当时盈利概率": str(x.get("当时盈利概率", "—"))}
            for _, x in g.iterrows()]
    return {"date": day, "time": tms[-1] if tms else "", "rows": rows,
            "pnl": float(g["_盈亏额"].sum()),
            "wins": int(sum(1 for x in rows if x["盈亏%"] > 0)),
            "losses": int(sum(1 for x in rows if x["盈亏%"] < 0))}


def _archive(d: dict) -> None:
    """SMTP 成功后归档一次；重复调用不会重复写入同一批记录。"""
    payload = d.pop("_archive_data", None)
    if payload is None:
        return
    rec, date_str, ptime, ledger_rows = payload
    _append_log(rec)
    try:
        import oos_ledger
        oos_ledger.record(date_str, ptime, ledger_rows)
        # 顺手回填到期的历史样本：真实IC才是判断因子好不好用的唯一硬证据。
        # 用带节流的壳，一天最多联网一次，不拖慢推送。
        oos_ledger.update_due()
    except Exception as e:
        print("OOS台账记录/回填失败(不影响推送):", e)


def _collect(precomputed=None, archive: bool = True) -> dict:
    date_str = _today()
    idx_close, idx_ma60, cold = app.market_temperature_impl()
    d = {
        "date": date_str,
        "tag": "低温期" if cold else "回暖期",
        "cold": cold,
        "idx_close": float(idx_close),
        "idx_ma60": float(idx_ma60),
        "capital": float(CAPITAL),
        "mined": [],          # 排雷清单
        "plan": [],           # 推荐列表（每只一个 dict）
        "n_picks": 0,
        "invest": 0.0,
        "left": 0.0,
        "exp_win": 0.0,       # 全止盈最好情形
        "exp_loss": 0.0,      # 全止损最坏情形
        "exp_pnl": 0.0,       # 按胜率加权的预期盈亏
        "max_drawdown": 0.0,  # 组合内最大回撤（最差那只）
        "review": None,       # 复盘摘要
        "last": None,         # 上一次推送的逐只表现（赚了多少/亏了多少）
        "note": "",           # 提前结束的单一提示（空仓等）
        "news_warn": "",      # 舆情接口降级警示（不阻断推荐，仅提示排雷可信度下降）
    }

    if precomputed is None:
        cand = app.screen_impl()               # 初筛（内部经 get_spot_impl 拉全市场行情）
        res = None
    else:
        cand, res = precomputed                # Web 预热结果：跨会话复用，不重复拉取和回测
    if len(cand) == 0:
        d["note"] = "今日初筛无符合条件的股票，空仓等待。"
        return d

    # v1.66 强势票模式：候选池按涨幅排序（旧逻辑按成交额）；邮件端用更大的候选池
    cand = cand.nlargest(app.CANDIDATES_PUSH, "涨跌幅" if app.STRONG_MODE else "成交额")
    if res is None:
        res = app.verify_impl(cand, lambda p, t: None)    # 无界面，进度回调置空
    if len(res) == 0:
        _hf = res.attrs.get("hist_failed", [])
        _nf = res.attrs.get("news_failed", [])
        if _nf and len(_nf) >= len(cand):
            d["note"] = "舆情数据源暂时不可用，候选股风险无法核实（这不是选股结论）。本次结果为空源于行情/回测环节，请稍后重试。"
        elif _hf and len(_hf) >= len(cand):
            d["note"] = "行情数据源暂时不可用（东财限流/新浪无有效返回），本次无法完成验证，不建议据此操作。"
        else:
            d["note"] = "候选股均未通过验证，今日不建议买入。"
        return d
    # IC 门控：训练期组合IC < IC_GATE → 信号偏弱，今日空仓
    ic_train = float(res.attrs.get("ic_train_composite") or 0.0)
    if ic_train < IC_GATE:
        d["note"] = f"因子近期信号偏弱（训练期组合IC={ic_train:+.4f} < {IC_GATE}），今日空仓不选股。"
        d["ic_train"] = round(ic_train, 4)
        d["ic_gate"] = True
        return d
    _nf = res.attrs.get("news_failed", [])
    if _nf:
        d["news_warn"] = f"舆情接口暂时取不到数据，{len(_nf)} 只候选风险未核实，已降级放行（未剔除），买入前请自行核对最新公告。"

    mined = res[res["有雷"]]
    if len(mined) > 0:
        d["mined"] = [{"名称": m["名称"], "代码": m["代码"], "标题": m["利空标题"]}
                      for _, m in mined.iterrows()]

    ranked = app.pick_top3(res, min(len(res), 20))   # 评分前20作候选池，只数交给收益优化器
    if len(ranked) == 0:
        d["note"] = "今日无股票通过扣费回测与排雷验证，空仓也是一种操作。"
        return d

    plan, n_picks = app.best_plan(ranked, CAPITAL)
    d["n_picks"] = int(n_picks)
    d["invest"] = float(plan["投入(含佣金)"].sum())
    d["left"] = float(d["capital"] - d["invest"])
    d["plan"], plan_metrics = build_plan_items(plan, ranked, d["capital"])
    d.update(plan_metrics)

    # —— 复盘摘要：直接附在邮件里，连网页都不用点开 ——
    try:
        _rv = app.review_impl()
        d["review"] = build_review(_rv)                 # 复用 app 复盘逻辑（只读历史推荐，不影响选股）
        d["last"] = build_last_batch(_rv)               # 上一次推送现在赚了还是亏了
    except Exception as e:                              # 复盘失败绝不影响正常推荐和发邮件
        print("复盘摘要生成失败(不影响推荐):", e)

    # 留档供周末复盘（带上推送时间，同一天多次推送才能在 web 里分开显示）
    _rec_cols = ["代码", "名称", "现价", "买入股数"]
    if "盈利概率" in plan.columns:                          # v1.46 留档当时的校准盈利概率，供复盘对照实际输赢
        _rec_cols.append("盈利概率")
    rec = plan[_rec_cols].copy()
    if "盈利概率" not in rec.columns:                       # 兼容异常路径：保证列存在，旧值留空
        rec["盈利概率"] = float("nan")
    rec.insert(0, "日期", date_str)
    ptime = _now_hm()
    rec.insert(1, "推送时间", ptime)
    rec["大盘标签"] = d["tag"]
    # 实盘 OOS 台账：同一次推送的评分与价格再记一份，事后按5/10日收益滚动算真实IC
    try:
        _sc = {str(s2["代码"]).zfill(6): float(s2["总分"]) for _, s2 in ranked.iterrows()
               if "总分" in ranked.columns and pd.notna(s2.get("总分"))}
        ledger_rows = [
            {"代码": p["代码"], "名称": p["名称"],
             "评分": _sc.get(str(p["代码"]).zfill(6)), "现价": float(p["现价"])}
            for _, p in plan.iterrows()]
        d["_archive_data"] = (rec, date_str, ptime, ledger_rows)
        if archive:
            _archive(d)
    except Exception as e:
        print("OOS台账记录失败(不影响推送):", e)
    return d


def _norm_pick(p: dict) -> dict:
    """补齐 ranked 派生的可选字段：网页端点没传 ranked 时这些字段缺失，统一补 None 表示"不展示" """
    return {**{"今日涨跌": None, "量比": None, "行业": "", "回测收益": None,
               "回测胜率": None, "最大回撤": None, "交易次数": None,
               "股东减持": "—", "异动警示": "—", "3日偏离%": None,
               "封板状态": "—", "封板依据": ""}, **p}


# ========== 纯文本版（不支持 HTML 的客户端兜底） ==========
def _last_text_lines(lb: dict) -> list:
    """上一次推送的逐只表现（纯文本）。空仓日也要给，所以抽成函数供两处复用。"""
    _when = f"{lb['date']} {lb['time']}" if lb["time"] else lb["date"]
    out = ["", f"【上一次推送 {_when} · {len(lb['rows'])} 只】现在怎么样："]
    for x in lb["rows"]:
        out.append(f"  {x['名称']} {x['股数']} 股 | 当时概率 {x.get('当时盈利概率', '—')} | "
                   f"推荐 {x['推荐价']:.2f} → 现价 {x['现价']:.2f}  "
                   f"{x['盈亏%']:+.1f}%（{x['盈亏额']:+.0f} 元）  {x['结果']}")
    out.append(f"  合计 {lb['pnl']:+.0f} 元（盈利 {lb['wins']} 只 / 亏损 {lb['losses']} 只）")
    return out


def _render_text(d: dict) -> str:
    lines = [f"大盘标签 {d['tag']}：沪深300 收盘 {d['idx_close']:.0f}，"
             f"60日均线 {d['idx_ma60']:.0f}", ""]

    if d["cold"]:
        lines.append("大盘处于低温期（系统性下跌段），今日建议空仓，以下仅为数据参考，不建议买入。")
        lines.append("")

    if d["note"]:
        if d.get("last"):                     # 空仓日也回顾上一次推送的赚亏
            lines += _last_text_lines(d["last"])
        lines.append(d["note"])
        return "\n".join(lines)

    if d["mined"]:
        lines.append(f"排雷：{len(d['mined'])} 只候选股近7天有利空新闻，已排除：")
        for m in d["mined"]:
            lines.append(f"  - {m['名称']}（{m['代码']}）：{m['标题']}")
        lines.append("")

    if d.get("news_warn"):
        lines += ["⚠️ " + d["news_warn"], ""]

    lines.append(f"今日推荐：本金 {d['capital']:.0f} 元，按本金+预期收益自动算出 {d['n_picks']} 只，"
                 f"计划投入 {d['invest']:.0f} 元，剩余 {d['left']:.0f} 元")
    lines.append("")
    for p0 in d["plan"]:
        p = _norm_pick(p0)
        lines.append(f"【{p['名称']}】{p['代码']}" + (f" · {p['行业']}" if p["行业"] else "")
                     + (f" · 股东减持 {p['股东减持']}" if p.get("股东减持", "—") != "—" else "")
                     + (f" · {p['异动警示']}" if str(p.get("异动警示", "—")).startswith("🔴") else "")
                     + (f" · {p['封板状态']}" if str(p.get("封板状态", "—")) != "—" else ""))
        if str(p.get("封板状态", "—")) != "—":
            lines.append(f"  ⚠️ 封板状态：{p['封板状态']}"
                         + (f"（{p['封板依据']}）" if p.get("封板依据") else "")
                         + " —— 封板封死基本买不到；开板回封/炸板回落请先核对盘口再挂单")
        chg = f"（今日 {p['今日涨跌']:+.2f}%）" if p["今日涨跌"] is not None else ""
        lines.append(
            f"  现价 {p['现价']:.2f} 元{chg} | 推荐价 {p['现价']:.2f} 元 | "
            f"买入 {p['股数']} 股 约 {p['投入']:.0f} 元（仓位 {p['仓位占比']:.0f}%）"
        )
        lines.append(
            f"  止损 {p['止损']:.2f} / 止盈 {p['止盈']:.2f} | "
            f"预计盈利 {p['预计盈利']:+.0f} 元 / 预计亏损 {p['预计亏损']:+.0f} 元"
            f"（盈亏比 {p['盈亏比']:.1f}，校准胜率 {p['盈利概率']:.0f}%）"
        )
        if p["回测收益"] is not None:      # 回测明细只有定时推送那条链路有
            extra = f" · 量比 {p['量比']:.2f}" if p["量比"] is not None else ""
            lines.append(
                f"  回测：收益 {p['回测收益']:+.1f}% · 胜率 {p['回测胜率']:.0f}% · "
                f"最大回撤 {p['最大回撤']:.1f}% · 交易 {p['交易次数']} 次{extra}"
            )
    lines.append("")
    lines.append(
        f"组合预期：按胜率加权 {d['exp_pnl']:+.0f} 元 | "
        f"全部止盈最好 {d['exp_win']:+.0f} 元 | 全部止损最坏 {d['exp_loss']:+.0f} 元"
    )

    # —— 上一次推送表现：赚了还是亏了、赚亏多少 ——
    lb = d.get("last")
    if lb:
        lines += _last_text_lines(lb)

    r = d["review"]
    if r:
        lines += ["", "【复盘】最近推荐表现（自动统计，无需打开网页）",
                  f"已出结果 {r['done']} 笔 | 胜率 {r['winrate']:.0f}% | "
                  f"累计盈亏 {r['pnl']:+.0f} 元",
                  f"盈利 {r['win_n']} 笔 {r['win_amt']:+.0f} 元 | "
                  f"亏损 {r['loss_n']} 笔 {r['loss_amt']:+.0f} 元",
                  f"共 {r['total']} 条 / {r['batches']} 批，平均每批 {r['avg_per_batch']:.1f} 只 | "
                  f"持有中 {r['holding']} 只，浮动 {r['holding_pnl']:+.0f} 元"]
        if r["bench"] is not None:
            lines.append(f"同期沪深300平均 {r['bench']:+.1f}% | 平均超额 {r['excess']:+.1f}%")
        for x in r["rows"]:
            lines.append(f"  {x['日期']} {x['名称']} {x['股数']} 股 | 当时概率 {x.get('当时盈利概率', '—')} | "
                         f"推荐价 {x['推荐价']:.2f} → 现价 {x['现价']:.2f} "
                         f"{x['结果']} {x['盈亏%']:+.1f}%（{x['盈亏额']:+.0f} 元）")
        lines.append("结论：" + r["conclusion"])

    lines += ["", "纪律：跌破止损价无条件卖出；持有超20个交易日不涨也卖。",
              "",
              "📊 网页版（点开自动看复盘，左侧输入框可直接改本金）：",
              "https://stock-picker-mi5bntxj6x4fzrntgtzvko.streamlit.app/",
              f"🔖 版本 {APP_VERSION}  ·  当前本金 {d['capital']:.0f} 元  ·  仓库：https://github.com/laowanghenlan/stock-picker",
              "（本邮件为量化程序自动生成，仅为历史数据推演，不构成投资建议）"]
    return "\n".join(lines)


# ========== HTML 版（卡片排版，全内联样式，兼容 QQ 邮箱） ==========
def _last_html(lb: dict) -> str:
    """上一次推送表现卡片（HTML）。空仓日也要给，所以抽成函数供两处复用。"""
    _when = f"{lb['date']} {lb['time']}" if lb["time"] else lb["date"]
    _pc = "#d93025" if lb["pnl"] >= 0 else "#1a7f37"            # A股：红涨绿跌
    h = ["<div style=\"border:1px solid #e6e9ee;border-radius:12px;padding:14px 16px;"
         "margin-bottom:14px;\">",
         f"<div style=\"font-size:13.5px;font-weight:700;color:#1f2328;margin-bottom:4px;\">"
         f"📌 上一次推送表现 · {_when}（{len(lb['rows'])} 只）</div>",
         f"<div style=\"font-size:12px;color:#8b949e;margin-bottom:10px;\">合计 "
         f"<b style=\"color:{_pc};font-size:14px;\">{lb['pnl']:+.0f} 元</b>"
         f"　盈利 {lb['wins']} 只 / 亏损 {lb['losses']} 只</div>",
         "<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" "
         "style=\"font-size:12.5px;color:#57606a;border-collapse:collapse;\">",
         "<tr style=\"color:#9aa4b1;font-size:11.5px;\">"
         "<td style=\"padding:6px 0;border-bottom:1px solid #eef1f4;\">名称</td>"
         "<td align=\"right\" style=\"border-bottom:1px solid #eef1f4;\">当时概率</td>"
         "<td align=\"right\" style=\"border-bottom:1px solid #eef1f4;\">推荐价→现价</td>"
         "<td align=\"right\" style=\"border-bottom:1px solid #eef1f4;\">盈亏</td></tr>"]
    for x in lb["rows"]:
        c = "#d93025" if x["盈亏%"] >= 0 else "#1a7f37"
        h.append(f"<tr><td style=\"padding:7px 0;border-bottom:1px solid #f4f6f9;\">{x['名称']}"
                 f"<br><span style=\"font-size:11px;color:#8b949e;\">{x['股数']} 股</span></td>"
                 f"<td align=\"right\" style=\"border-bottom:1px solid #f4f6f9;color:#1a73e8;\">"
                 f"{x.get('当时盈利概率', '—')}</td>"
                 f"<td align=\"right\" style=\"border-bottom:1px solid #f4f6f9;\">"
                 f"{x['推荐价']:.2f}→{x['现价']:.2f}</td>"
                 f"<td align=\"right\" style=\"border-bottom:1px solid #f4f6f9;color:{c};\">"
                 f"{x['盈亏%']:+.1f}%<br><span style=\"font-size:11px;\">"
                 f"{x['盈亏额']:+.0f} 元</span></td></tr>")
    h.append("</table></div>")
    return "".join(h)


def _render_html(d: dict) -> str:
    # 回暖期蓝色 / 低温期橙色
    head_bg = ("linear-gradient(135deg,#d9822b,#b8690f)" if d["cold"]
               else "linear-gradient(135deg,#1a73e8,#0b57d0)")
    head_sub = ("系统性下跌段，建议空仓观察" if d["cold"] else "趋势向上，可择优参与")

    h = []
    h.append(f"<div style=\"background:#eef1f5;padding:26px 12px;font-family:{FONT};\">")
    h.append("<div style=\"max-width:640px;margin:0 auto;background:#ffffff;border-radius:16px;"
             "overflow:hidden;border:1px solid #e3e8ef;\">")

    # —— 头部 ——
    h.append(f"<div style=\"background:{head_bg};padding:26px 26px 22px;\">")
    h.append(f"<div style=\"color:#ffffff;font-size:12px;letter-spacing:2px;opacity:.88;\">"
             f"老王每日选股 · {d['date']}</div>")
    h.append(f"<div style=\"color:#ffffff;font-size:26px;font-weight:700;margin-top:8px;"
             f"letter-spacing:1px;\">{d['tag']}</div>")
    h.append(f"<div style=\"color:#ffffff;font-size:13px;opacity:.92;margin-top:8px;\">"
             f"沪深300 收盘 {d['idx_close']:.0f} · 60日均线 {d['idx_ma60']:.0f}</div>")
    h.append(f"<div style=\"color:#ffffff;font-size:12px;opacity:.8;margin-top:4px;\">{head_sub}</div>")
    h.append("</div>")

    h.append("<div style=\"padding:22px 26px 6px;\">")

    # —— 低温期警示 ——
    if d["cold"]:
        h.append("<div style=\"background:#fff5e6;border-left:4px solid #e8a33d;padding:12px 14px;"
                 "border-radius:8px;font-size:13px;color:#8a5a00;line-height:1.7;margin-bottom:18px;\">"
                 "大盘处于低温期（系统性下跌段），今日建议空仓，以下仅为数据参考，不建议买入。</div>")

    # —— 提前结束（空仓等） ——
    if d["note"]:
        if d.get("last"):                     # 空仓日也回顾上一次推送的赚亏
            h.append(_last_html(d["last"]))
        h.append("<div style=\"background:#f4f7fb;border:1px solid #dbe5f2;padding:20px;"
                 "border-radius:12px;font-size:14px;color:#33475b;text-align:center;line-height:1.7;\">"
                 f"{d['note']}</div>")
        h.append("</div>")
        h.append(_html_footer(d))
        return _html_wrap("".join(h))

    # —— 排雷 ——
    if d["mined"]:
        h.append("<div style=\"background:#fdf3f2;border:1px solid #ffd8d3;border-radius:12px;"
                 "padding:14px 16px;margin-bottom:18px;\">")
        h.append(f"<div style=\"font-size:13px;font-weight:700;color:#b3261e;margin-bottom:8px;\">"
                 f"⚠ 排雷：{len(d['mined'])} 只候选股近7天有利空，已排除</div>")
        for m in d["mined"]:
            h.append(f"<div style=\"font-size:13px;color:#5f6b7a;line-height:1.8;\">"
                     f"· {m['名称']}（{m['代码']}）{m['标题']}</div>")
        h.append("</div>")

    # —— 舆情降级警示（不阻断推荐）——
    if d.get("news_warn"):
        h.append("<div style=\"background:#fff8e6;border:1px solid #f0e0b0;border-radius:12px;"
                 "padding:12px 16px;margin-bottom:18px;font-size:13px;color:#8a5a00;line-height:1.7;\">"
                 f"⚠ {d['news_warn']}</div>")

    # —— 概要统计 ——
    h.append("<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" "
             "style=\"background:#f7f9fc;border-radius:12px;margin-bottom:20px;\"><tr>")
    for label, val in [("本金", f"{d['capital']:.0f}"),
                       ("推荐", f"{d['n_picks']} 只"),
                       ("投入", f"{d['invest']:.0f}"),
                       ("剩余", f"{d['left']:.0f}")]:
        h.append(f"<td align=\"center\" style=\"padding:14px 4px;\">"
                 f"<div style=\"font-size:11.5px;color:#8b949e;margin-bottom:4px;\">{label}</div>"
                 f"<div style=\"font-size:18px;font-weight:700;color:#1f2328;\">{val}</div></td>")
    h.append("</tr></table>")

    # —— 组合预期（按胜率加权 / 最好 / 最坏） ——
    pnl_color = "#d93025" if d["exp_pnl"] >= 0 else "#1a7f37"
    h.append("<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" "
             "style=\"background:#f7f9fc;border-radius:12px;margin:-8px 0 20px;\"><tr>")
    for label, val, color in [("组合预期收益", f"{d['exp_pnl']:+.0f} 元", pnl_color),
                              ("全部止盈最好", f"{d['exp_win']:+.0f} 元", "#d93025"),
                              ("全部止损最坏", f"{d['exp_loss']:+.0f} 元", "#1a7f37"),
                              ("最大回撤", (f"{d['max_drawdown']:.1f}%"
                                            if d.get("max_drawdown") is not None else "—"), "#57606a")]:
        h.append(f"<td align=\"center\" style=\"padding:12px 4px;\">"
                 f"<div style=\"font-size:11.5px;color:#8b949e;margin-bottom:4px;\">{label}</div>"
                 f"<div style=\"font-size:15px;font-weight:700;color:{color};\">{val}</div></td>")
    h.append("</tr></table>")
    # —— 推荐卡片（现价/推荐价/盈亏/回测 全部展开） ——
    for p0 in d["plan"]:
        p = _norm_pick(p0)
        has_chg = p["今日涨跌"] is not None
        chg_color = "#d93025" if (p["今日涨跌"] or 0) >= 0 else "#1a7f37"   # A股：红涨绿跌
        chg_html = (f"<span style=\"font-size:12px;margin-left:6px;\">{p['今日涨跌']:+.2f}%</span>"
                    if has_chg else "")
        h.append("<div style=\"border:1px solid #e6e9ee;border-radius:12px;padding:16px 18px;"
                 "margin-bottom:12px;\">")
        # 标题行：名称/代码/行业 + 现价与今日涨跌
        _reduce = p.get("股东减持", "—")
        _reduce_html = ""
        if _reduce != "—":
            _rc = "#d93025" if "新减持" in _reduce else "#8b949e"   # 🔴新减持红色醒目，普通减持灰色
            _reduce_html = (f"<span style=\"font-size:11px;color:{_rc};font-weight:400;\">"
                            f" · {_reduce}</span>")
        # v1.69 异动警示：🔴红色醒目、🔵急跌蓝色，与 web 同口径，纯展示不参与选股
        _abn = str(p.get("异动警示", "—") or "—")
        _abn_html = ""
        if _abn.startswith("🔴"):
            _abn_html = f"<span style=\"font-size:11px;color:#d93025;font-weight:700;\"> · {_abn}</span>"
        elif _abn.startswith("🔵"):
            _abn_html = f"<span style=\"font-size:11px;color:#1a73e8;font-weight:400;\"> · {_abn}</span>"
        # v1.70 封板状态：🔴封死/炸板红色、🟠开板回封橙色，与 web 同口径，纯展示
        _lu = str(p.get("封板状态", "—") or "—")
        _lu_html = ""
        if _lu != "—":
            _lu_color = "#d93025" if _lu.startswith("🔴") else "#BA7517"
            _lu_html = (f"<span style=\"font-size:11px;color:{_lu_color};font-weight:700;\"> · {_lu}</span>")
        h.append("<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\"><tr>"
                 f"<td style=\"font-size:16px;font-weight:700;color:#1f2328;\">{p['名称']}"
                 f"<span style=\"font-size:12px;color:#8b949e;font-weight:400;\"> {p['代码']}</span>"
                 + (f"<span style=\"font-size:11.5px;color:#8b949e;font-weight:400;\"> · {p['行业']}</span>"
                    if p["行业"] else "")
                 + _reduce_html + _abn_html + _lu_html
                 + f"</td><td align=\"right\" style=\"font-size:19px;font-weight:700;color:{chg_color};\">"
                 f"{p['现价']:.2f}{chg_html}</td></tr></table>")
        if _lu != "—":
            _lu_note = str(p.get("封板依据", "") or "")
            h.append(f"<div style=\"margin-top:6px;padding:7px 10px;background:#fff4f4;"
                     f"border-left:3px solid #d93025;border-radius:4px;font-size:11.5px;"
                     f"color:{_lu_color};\">⚠️ 封板状态：<b>{_lu}</b>"
                     + (f"　{_lu_note}" if _lu_note else "")
                     + " —— 封板封死基本买不到；开板回封/炸板回落请先核对盘口再挂单</div>")

        # 推荐价 / 买入 / 投入 / 仓位 / 止损 / 止盈 / 盈亏比
        h.append("<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" "
                 "style=\"margin-top:12px;font-size:13px;color:#57606a;border-collapse:collapse;\">")
        h.append(f"<tr><td style=\"padding:4px 0;\">推荐价 <b style=\"color:#1a73e8;\">{p['现价']:.2f}</b></td>"
                 f"<td style=\"padding:4px 0;\">买入 <b style=\"color:#1f2328;\">{p['股数']} 股</b></td>"
                 f"<td style=\"padding:4px 0;\">投入 <b style=\"color:#1f2328;\">{p['投入']:.0f} 元</b>"
                 f"<span style=\"color:#9aa4b1;\">（仓位 {p['仓位占比']:.0f}%）</span></td></tr>")
        h.append(f"<tr><td style=\"padding:4px 0;color:#1a7f37;\">止损 <b>{p['止损']:.2f}</b></td>"
                 f"<td style=\"padding:4px 0;color:#d93025;\">止盈 <b>{p['止盈']:.2f}</b></td>"
                 f"<td style=\"padding:4px 0;\">盈亏比 <b style=\"color:#1f2328;\">{p['盈亏比']:.1f}</b></td></tr>")
        h.append("</table>")

        # 预期盈亏条：校准胜率 / 预计盈利 / 预计亏损 / 量比
        h.append("<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" "
                 "style=\"margin-top:10px;background:#f7f9fc;border-radius:8px;\"><tr>")
        h.append(f"<td align=\"center\" style=\"padding:9px 4px;\">"
                 f"<div style=\"font-size:11px;color:#8b949e;\">校准胜率</div>"
                 f"<div style=\"font-size:14px;font-weight:700;color:#1a73e8;\">{p['盈利概率']:.0f}%</div></td>")
        h.append(f"<td align=\"center\" style=\"padding:9px 4px;\">"
                 f"<div style=\"font-size:11px;color:#8b949e;\">预计盈利</div>"
                 f"<div style=\"font-size:14px;font-weight:700;color:#d93025;\">{p['预计盈利']:+.0f} 元</div></td>")
        h.append(f"<td align=\"center\" style=\"padding:9px 4px;\">"
                 f"<div style=\"font-size:11px;color:#8b949e;\">预计亏损</div>"
                 f"<div style=\"font-size:14px;font-weight:700;color:#1a7f37;\">{p['预计亏损']:+.0f} 元</div></td>")
        vr = f"{p['量比']:.2f}" if p["量比"] is not None else "—"
        h.append(f"<td align=\"center\" style=\"padding:9px 4px;\">"
                 f"<div style=\"font-size:11px;color:#8b949e;\">量比</div>"
                 f"<div style=\"font-size:14px;font-weight:700;color:#1f2328;\">{vr}</div></td>")
        h.append("</tr></table>")

        # 回测明细（一行小字，只有定时推送链路有这些字段）
        if p["回测收益"] is not None:
            h.append(f"<div style=\"font-size:11.5px;color:#9aa4b1;margin-top:10px;\">"
                     f"回测：收益 {p['回测收益']:+.1f}% · 胜率 {p['回测胜率']:.0f}% · "
                     f"最大回撤 {p['最大回撤']:.1f}% · 交易 {p['交易次数']} 次</div>")
        h.append("</div>")

    # —— 上一次推送表现（赚了还是亏了） ——
    lb = d.get("last")
    if lb:
        h.append(_last_html(lb))

    # —— 复盘 ——
    r = d["review"]
    if r:
        h.append("<div style=\"border-top:1px dashed #e6e9ee;margin-top:10px;padding-top:18px;\">")
        h.append("<div style=\"font-size:14px;font-weight:700;color:#1f2328;margin-bottom:12px;\">"
                 "📊 复盘 · 最近推荐表现</div>")
        h.append("<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" "
                 "style=\"margin-bottom:10px;\"><tr>")
        for label, val, color in [("已出结果", f"{r['done']} 笔", "#1f2328"),
                                  ("胜率", f"{r['winrate']:.0f}%", "#1a7f37"),
                                  ("累计盈亏", f"{r['pnl']:+.0f} 元",
                                   "#d93025" if r["pnl"] >= 0 else "#1a7f37")]:
            h.append(f"<td align=\"center\"><div style=\"font-size:11.5px;color:#8b949e;\">{label}</div>"
                     f"<div style=\"font-size:16px;font-weight:700;color:{color};margin-top:3px;\">"
                     f"{val}</div></td>")
        h.append("</tr></table>")
        h.append(
            f"<div style=\"font-size:12.5px;color:#57606a;text-align:center;margin-bottom:6px;\">"
            f"盈利 {r['win_n']} 笔 <span style=\"color:#d93025;font-weight:700;\">"
            f"{r['win_amt']:+.0f} 元</span> ｜ 亏损 {r['loss_n']} 笔 "
            f"<span style=\"color:#1a7f37;font-weight:700;\">{r['loss_amt']:+.0f} 元</span></div>")
        h.append(
            f"<div style=\"font-size:11.5px;color:#8b949e;text-align:center;margin-bottom:10px;\">"
            f"共 {r['total']} 条 / {r['batches']} 批，平均每批 {r['avg_per_batch']:.1f} 只 ｜ "
            f"持有中 {r['holding']} 只，浮动 {r['holding_pnl']:+.0f} 元（未计入胜率）</div>")
        if r["bench"] is not None:
            h.append(f"<div style=\"font-size:12.5px;color:#8b949e;text-align:center;margin-bottom:12px;\">"
                     f"同期沪深300平均 {r['bench']:+.1f}% · 平均超额 {r['excess']:+.1f}%</div>")
        if r["rows"]:
            h.append("<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" "
                     "style=\"font-size:12.5px;color:#57606a;border-collapse:collapse;\">")
            h.append("<tr style=\"color:#9aa4b1;font-size:11.5px;\">"
                     "<td style=\"padding:6px 0;border-bottom:1px solid #eef1f4;\">日期</td>"
                     "<td style=\"border-bottom:1px solid #eef1f4;\">名称</td>"
                     "<td align=\"right\" style=\"border-bottom:1px solid #eef1f4;\">当时概率</td>"
                     "<td align=\"right\" style=\"border-bottom:1px solid #eef1f4;\">推荐价→现价</td>"
                     "<td align=\"right\" style=\"border-bottom:1px solid #eef1f4;\">结果</td>"
                     "<td align=\"right\" style=\"border-bottom:1px solid #eef1f4;\">盈亏</td></tr>")
            for x in r["rows"]:
                c = "#d93025" if x["盈亏%"] >= 0 else "#1a7f37"      # A股：红涨绿跌
                h.append(f"<tr><td style=\"padding:7px 0;border-bottom:1px solid #f4f6f9;\">{x['日期']}</td>"
                         f"<td style=\"border-bottom:1px solid #f4f6f9;\">{x['名称']}"
                         f"<br><span style=\"font-size:11px;color:#8b949e;\">{x['股数']} 股</span></td>"
                         f"<td align=\"right\" style=\"border-bottom:1px solid #f4f6f9;color:#1a73e8;\">"
                         f"{x.get('当时盈利概率', '—')}</td>"
                         f"<td align=\"right\" style=\"border-bottom:1px solid #f4f6f9;\">"
                         f"{x['推荐价']:.2f}→{x['现价']:.2f}</td>"
                         f"<td align=\"right\" style=\"border-bottom:1px solid #f4f6f9;\">{x['结果']}</td>"
                         f"<td align=\"right\" style=\"border-bottom:1px solid #f4f6f9;color:{c};\">"
                         f"{x['盈亏%']:+.1f}%<br><span style=\"font-size:11px;\">"
                         f"{x['盈亏额']:+.0f} 元</span></td></tr>")
            h.append("</table>")
        if r["conclusion"]:
            h.append(f"<div style=\"font-size:12.5px;color:#57606a;margin-top:10px;line-height:1.7;\">"
                     f"结论：{r['conclusion']}</div>")
        h.append("</div>")

    # —— 纪律 ——
    h.append("<div style=\"background:#f7f9fb;border-radius:10px;padding:14px 16px;margin:20px 0 16px;"
             "font-size:12.5px;color:#57606a;line-height:1.8;\">"
             "<b style=\"color:#1f2328;\">交易纪律</b><br>"
             "跌破止损价无条件卖出；持有超20个交易日不涨也卖。</div>")

    # —— 按钮 ——
    h.append("<a href=\"https://stock-picker-mi5bntxj6x4fzrntgtzvko.streamlit.app/\" "
             "style=\"display:block;background:#1a73e8;color:#ffffff;text-align:center;padding:13px;"
             "border-radius:10px;font-size:14px;font-weight:700;text-decoration:none;\">"
             "打开网页版看完整复盘</a>")
    h.append(f"<div style=\"text-align:center;margin-top:10px;font-size:12.5px;color:#8b949e;\">"
             f"改本金：打开网页，左侧输入框直接修改（当前 {d['capital']:.0f} 元）</div>")

    h.append("</div>")
    h.append(_html_footer(d))
    return _html_wrap("".join(h))


def _html_footer(d: dict) -> str:
    return ("<div style=\"padding:18px 26px 24px;border-top:1px solid #eef1f4;\">"
            f"<div style=\"font-size:11.5px;color:#9aa4b1;line-height:1.9;font-family:{FONT};\">"
            f"版本 {APP_VERSION} · "
            "<a href=\"https://github.com/laowanghenlan/stock-picker\" "
            "style=\"color:#9aa4b1;text-decoration:none;\">laowanghenlan/stock-picker</a><br>"
            "本邮件为量化程序自动生成，仅为历史数据推演，不构成投资建议"
            "</div></div>")


def _html_wrap(inner: str) -> str:
    return ("<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "</head><body style=\"margin:0;padding:0;background:#eef1f5;\">"
            + inner + "</body></html>")


def build_email() -> tuple:
    """跑一遍完整选股流程，返回 (纯文本正文, HTML正文)，不在发送前归档。"""
    d = _collect(archive=False)
    return _render_text(d), _render_html(d)


def send(text: str, html: str):
    """通过QQ邮箱SMTP发送（授权码从 Streamlit Secrets 或本地环境变量注入）。"""
    _, _, cold = app.market_temperature_impl()
    tag = "低温期" if cold else "回暖期"
    msg = MIMEMultipart("alternative")
    msg["From"] = TO_ADDR
    msg["To"] = TO_ADDR
    _slot_tag = "晚间" if _slot() == "pm" else "早间"
    msg["Subject"] = Header(f"【{tag}】老王每日选股 {_today()[5:]}·{_slot_tag}", "utf-8")
    # 顺序不能反：先纯文本后 HTML，客户端会优先显示最后一段
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.qq.com", 465) as s:
        s.login(TO_ADDR, AUTH_CODE)
        s.sendmail(TO_ADDR, [TO_ADDR], msg.as_string())


if __name__ == "__main__":
    # 当天已发的判重已在文件顶部（import app 之前）完成，这里只负责发送
    try:
        d = _collect(archive=False)
        send(_render_text(d), _render_html(d))
        _archive(d)
        _mark_sent_today()
        print("推送成功")
    except Exception as e:
        print(f"推送失败: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)
