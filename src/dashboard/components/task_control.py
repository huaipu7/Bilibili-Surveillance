"""
任务控制面板 — Phase 5 自动化控制 + 报告管理
连接数据库开关 + APScheduler 调度器 + 手动触发 + 导出报告
"""
import datetime
import time as _time
import streamlit as st
from src.dashboard.theme import COLORS
from src.dashboard.data_provider import get_task_status, list_reports
from src.crawler.scheduler import crawl_by_keywords
from src.crawler.covers import download_cover
from src.database.repository import upsert_video, upsert_discovered_owner, batch_upsert_comments
from src.logger import setup_logger
from config import REPORTS_DIR, BILIBILI


@st.cache_data(ttl=120)
def _check_bilibili_api():
    """轻量测试B站API连通性"""
    try:
        from src.crawler.bilibili_api import search_videos
        results = search_videos("崩铁", page=1, page_size=1)
        return ("normal", f"响应正常 · 可搜索") if results else ("warn", "搜索无结果")
    except Exception as e:
        return ("error", f"连接异常: {str(e)[:40]}")


def render():
    st.markdown('<div class="section-title">⚙️ 任务控制中心</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">管理自动化任务 · 点击切换开关即时生效 · 状态持久化至数据库</div>',
        unsafe_allow_html=True,
    )

    tm = st.session_state.get("task_manager")
    tasks = get_task_status()

    # ── 后台任务运行状态横幅（仅 APScheduler 定时任务） ──
    running_task_names = []
    if tm:
        for t in tasks:
            if tm.is_running(t["key"]):
                running_task_names.append(t["name"])
    if running_task_names:
        names = "、".join(running_task_names)
        st.warning(f"⏳ **{names}** 正在后台运行中，请耐心等待...")

    col1, col2 = st.columns([1.6, 1])

    with col1:
        st.markdown(
            '<div class="card" style="padding:0.3rem 1.2rem 0.8rem 1.2rem;">',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div style="color:#BBB;font-size:0.8rem;font-weight:500;padding:0.5rem 0 0.2rem 0;'
            'border-bottom:1px solid rgba(255,255,255,0.05);margin-bottom:0.3rem;">'
            '定时任务开关</div>',
            unsafe_allow_html=True,
        )

        for i, t in enumerate(tasks):
            is_on = t["status"] == "on"
            bg = "rgba(0,255,136,0.03)" if is_on else "transparent"
            border = "1px solid rgba(0,255,136,0.1)" if is_on else "1px solid transparent"

            cols = st.columns([0.05, 3.2, 1.2, 0.8])
            with cols[1]:
                st.markdown(
                    f'<div style="padding:0.5rem 0;background:{bg};border-radius:4px;margin:0.1rem 0;'
                    f'border:{border};">'
                    f'<div style="display:flex;align-items:center;gap:0.6rem;padding:0 0.5rem;">'
                    f'<div style="flex:1;min-width:0;">'
                    f'<span style="color:#EEE;font-size:0.85rem;font-weight:500;">{t["name"]}</span>'
                    f'<span style="color:#666;font-size:0.72rem;margin-left:0.5rem;">{t["desc"]}</span>'
                    f'</div>'
                    f'</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with cols[2]:
                st.markdown(
                    f'<div style="padding:0.5rem 0;text-align:center;background:{bg};border-radius:4px;'
                    f'margin:0.1rem 0;border:{border};">'
                    f'<span style="color:{("#00CC66" if is_on else "#888")};font-size:0.75rem;">'
                    f'{"🟢 已开启" if is_on else "⚪ 已关闭"}</span></div>',
                    unsafe_allow_html=True,
                )
            with cols[3]:
                btn_label = "⏹ 关闭" if is_on else "▶ 开启"
                if st.button(btn_label, key=f"btn_{t['key']}", use_container_width=True):
                    if tm:
                        if is_on:
                            tm.stop_task(t["key"])
                        else:
                            tm.start_task(t["key"])
                    st.rerun()

        st.markdown("</div>", unsafe_allow_html=True)

    with col2:
        st.markdown(
            '<div class="card" style="padding:0.5rem 1rem;">'
            '<div style="color:#BBB;font-size:0.85rem;font-weight:500;padding:0.3rem 0 0.5rem 0;'
            'border-bottom:1px solid rgba(255,255,255,0.05);">📋 执行记录</div>',
            unsafe_allow_html=True,
        )

        logs = tm.get_logs(limit=12) if tm else []

        if logs:
            rows = ""
            for log in logs:
                icon = {"success": "✅ 完成", "warning": "⚠️ 警告", "failed": "❌ 失败"}.get(
                    log["status"], "❓"
                )
                rows += (
                    f'<div style="display:flex;align-items:center;gap:0.4rem;'
                    f'padding:0.3rem 0.3rem;font-size:0.75rem;'
                    f'border-bottom:1px solid rgba(255,255,255,0.03);">'
                    f'<span style="flex:0 0 40%;color:#AAA;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{log["task_name"]}</span>'
                    f'<span style="flex:0 0 32%;color:#666;">{log.get("time","")[-8:]}</span>'
                    f'<span style="flex:0 0 28%;text-align:right;">{icon}</span>'
                    f'</div>'
                )
            st.markdown(
                f'<div style="max-height:320px;overflow-y:auto;">{rows}</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div style="padding:1rem 0;text-align:center;color:#555;font-size:0.8rem;">'
                '暂无执行记录</div>',
                unsafe_allow_html=True,
            )

        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("---")

    st.markdown(
        '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.5rem;">🔧 手动操作</div>',
        unsafe_allow_html=True,
    )

    # ── API 连通性指示 ──
    api_status, api_msg = _check_bilibili_api()
    status_icon = {"normal": "🟢", "warn": "🟡", "error": "🔴"}
    st.markdown(
        f'<div style="display:flex;align-items:center;gap:0.5rem;margin-bottom:0.8rem;'
        f'padding:0.3rem 0.8rem;background:rgba(255,255,255,0.03);border-radius:6px;'
        f'font-size:0.8rem;color:#AAA;">'
        f'<span>{status_icon.get(api_status, "⚪")}</span>'
        f'<span>B站API: {api_msg}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )

    col_btn, col_refresh = st.columns([3, 1])
    with col_refresh:
        force_refresh = st.checkbox("🔄 强制更新", value=False, help="勾选后跳过缓存，重新请求B站API")

    # ── 分组按钮：数据采集 ──
    st.markdown(
        '<div style="color:#B0B0B0;font-size:0.85rem;font-weight:500;margin:0.3rem 0 0.3rem 0;">📡 数据采集</div>',
        unsafe_allow_html=True,
    )
    rc1, rc2, rc3, rc4 = st.columns(4)
    with rc1:
        crawl_clicked = st.button("🔄 立即采集", use_container_width=True, type="primary")
    with rc2:
        hot_clicked = st.button("🔥 热门追踪", use_container_width=True)
    with rc3:
        analysis_clicked = st.button("📊 运行分析", use_container_width=True)
    with rc4:
        pass

    # ── 分组按钮：分析洞察 ──
    st.markdown(
        '<div style="color:#B0B0B0;font-size:0.85rem;font-weight:500;margin:0.5rem 0 0.3rem 0;">🧠 分析洞察</div>',
        unsafe_allow_html=True,
    )
    ra1, ra2, ra3, ra4 = st.columns(4)
    with ra1:
        topic_clicked = st.button("💡 话题挖掘", use_container_width=True)
    with ra2:
        insight_clicked = st.button("📊 洞察简报", use_container_width=True)
    with ra3:
        prediction_clicked = st.button("🚀 爆款预测", use_container_width=True)
    with ra4:
        report_clicked = st.button("📝 生成周报", use_container_width=True)

    if api_status == "normal":
        st.caption("✅ B站API连接正常 · 按钮点击后实时执行，结果记录在右侧日志中")
    else:
        st.caption("⚠️ B站API状态异常，部分功能可能不可用")

    # ── 立即采集（含实时进度仪表盘） ──
    if crawl_clicked:
        total_kw = len(BILIBILI["search_keywords"])
        col_kw, col_vid, col_cmt = st.columns(3)
        kw_metric_ph = col_kw.empty()
        vid_metric_ph = col_vid.empty()
        cmt_metric_ph = col_cmt.empty()
        kw_metric_ph.metric("📌 关键词进度", f"0/{total_kw}")
        vid_metric_ph.metric("🎬 视频采集", "0")
        cmt_metric_ph.metric("💬 评论累计", "0")

        kw_table_ph = st.empty()
        _init_rows = "".join(
            f'<tr><td style="text-align:center;">⬜</td>'
            f'<td>{kw}</td>'
            f'<td style="text-align:center;color:#555;">-</td>'
            f'<td style="text-align:center;color:#555;">-</td></tr>'
            for kw in BILIBILI["search_keywords"]
        )
        kw_table_ph.markdown(
            f'<div style="max-height:260px;overflow-y:auto;margin:0.3rem 0;">'
            f'<table class="data-table">'
            f'<tr><th style="text-align:center;width:50px;">状态</th>'
            f'<th>关键词</th>'
            f'<th style="text-align:center;width:80px;">视频</th>'
            f'<th style="text-align:center;width:80px;">评论</th></tr>'
            f'{_init_rows}</table></div>',
            unsafe_allow_html=True,
        )

        timing_ph = st.empty()
        timing_ph.markdown(
            '<div style="color:#888;font-size:0.85rem;padding:0.2rem 0;font-family:monospace;">'
            '⏱ 已用: 00:00 | 预计剩余: -- | 当前: 等待开始...</div>',
            unsafe_allow_html=True,
        )

        progress_bar_ph = st.empty()

        with st.status("🔄 **正在采集B站数据...**", expanded=True) as status:
            progress_lines = []
            _start_ts = _time.time()

            def on_keyword_progress(kw_stats):
                done = sum(1 for s in kw_stats.values() if s["status"] == "done")
                running_name = ""
                total_v = 0
                total_c = 0
                for kw, s in kw_stats.items():
                    total_v += s["videos"]
                    total_c += s["comments"]
                    if s["status"] == "running":
                        running_name = kw

                kw_metric_ph.metric("📌 关键词进度", f"{done}/{total_kw}")
                vid_metric_ph.metric("🎬 视频采集", str(total_v))
                cmt_metric_ph.metric("💬 评论累计", f"{total_c:,}")

                kw_rows = ""
                for kw, s in kw_stats.items():
                    if s["status"] == "done":
                        icon = "✅"
                        vd = str(s["videos"]) if s["videos"] else "0"
                        cd = str(s["comments"]) if s["comments"] else "0"
                    elif s["status"] == "running":
                        icon = "🔄"
                        vd = '<span style="color:#00D4FF;">采集中...</span>'
                        cd = str(s["comments"]) if s["comments"] else "..."
                    else:
                        icon = "⬜"
                        vd = '<span style="color:#555;">-</span>'
                        cd = '<span style="color:#555;">-</span>'
                    kw_rows += (
                        f'<tr><td style="text-align:center;">{icon}</td>'
                        f'<td>{kw}</td>'
                        f'<td style="text-align:center;">{vd}</td>'
                        f'<td style="text-align:center;">{cd}</td></tr>'
                    )
                kw_table_ph.markdown(
                    f'<div style="max-height:260px;overflow-y:auto;margin:0.3rem 0;">'
                    f'<table class="data-table">'
                    f'<tr><th style="text-align:center;width:50px;">状态</th>'
                    f'<th>关键词</th>'
                    f'<th style="text-align:center;width:80px;">视频</th>'
                    f'<th style="text-align:center;width:80px;">评论</th></tr>'
                    f'{kw_rows}</table></div>',
                    unsafe_allow_html=True,
                )

                pct = done / total_kw if total_kw > 0 else 0
                progress_bar_ph.progress(pct, text=f"关键词 {done}/{total_kw}")

                elapsed = _time.time() - _start_ts
                elapsed_str = f"{int(elapsed // 60):02d}:{int(elapsed % 60):02d}"
                if done > 0 and done < total_kw:
                    eta_secs = elapsed / done * (total_kw - done)
                    eta_str = f"{int(eta_secs // 60):02d}:{int(eta_secs % 60):02d}"
                else:
                    eta_str = "--"
                current_kw = f" | 当前: {running_name}" if running_name else ""
                timing_ph.markdown(
                    f'<div style="color:#888;font-size:0.85rem;padding:0.2rem 0;font-family:monospace;">'
                    f'⏱ 已用: {elapsed_str} | 预计剩余: {eta_str}{current_kw}</div>',
                    unsafe_allow_html=True,
                )

                status.update(
                    label=f"🔄 采集进度: {done}/{total_kw} 关键词 · {total_v} 视频 · {total_c:,} 评论",
                    state="running",
                )

            def on_progress(msg, current=None, total=None):
                progress_lines.append(msg)
                if current is not None and total and total > 0:
                    progress_bar_ph.progress(current / total,
                                             text=f"视频 {current}/{total}")

            logger = setup_logger("manual_crawl")
            saved = 0
            agg_delta = {"view_count": 0, "like_count": 0, "updated": 0, "new": 0}
            try:
                videos = crawl_by_keywords(
                    pages=2,
                    on_progress=on_progress,
                    on_keyword_progress=on_keyword_progress,
                    force_refresh=force_refresh,
                )

                status.update(label=f"📦 正在写入数据库 {len(videos)} 个视频...", state="running")
                for v in videos:
                    result = upsert_video(
                        bvid=v["bvid"], title=v["title"], author=v.get("author", ""),
                        mid=v.get("mid", 0), view_count=v.get("view", 0),
                        like_count=v.get("like", 0), coin_count=v.get("coin", 0),
                        favorite_count=v.get("favorite", 0), danmaku_count=v.get("danmaku", 0),
                        reply_count=v.get("reply", 0), description=v.get("description", ""),
                        pic_url=v.get("pic", ""), pubdate=v.get("pubdate", 0),
                        duration=v.get("duration", 0),
                    )
                    if v.get("pic"):
                        download_cover(v["pic"], v["bvid"])
                    delta = result["delta"]
                    if delta:
                        agg_delta["updated"] += 1
                        agg_delta["view_count"] += delta.get("view_count", {}).get("diff", 0)
                        agg_delta["like_count"] += delta.get("like_count", {}).get("diff", 0)
                    else:
                        agg_delta["new"] += 1

                    if v.get("mid"):
                        upsert_discovered_owner(
                            mid=v["mid"], name=v.get("author", f"UP{v['mid']}"),
                            follower_count=v.get("follower", 0),
                        )
                    if v.get("comments"):
                        batch_upsert_comments(v["comments"])
                    saved += 1

                status.update(label="🧠 正在运行情感分析...", state="running")
                from src.tasks.jobs import sentiment_scan
                sentiment_scan()

                status.update(label="🔔 正在运行预警检测...", state="running")
                from src.tasks.alert import run_all_checks
                run_all_checks()

                progress_bar_ph.progress(1.0, text=f"✅ {saved}/{saved}")
                elapsed_total = _time.time() - _start_ts
                elapsed_str = f"{int(elapsed_total // 60):02d}分{int(elapsed_total % 60):02d}秒"

                kw_metric_ph.metric("📌 关键词进度", f"✅ {total_kw}/{total_kw}")
                summary_parts = [f"✅ 采集完成，共 {saved} 个视频"]
                if agg_delta["new"]:
                    summary_parts.append(f"🆕 新增 {agg_delta['new']}")
                if agg_delta["updated"]:
                    summary_parts.append(f"🔄 更新 {agg_delta['updated']}")
                if agg_delta["view_count"]:
                    v = agg_delta["view_count"]
                    summary_parts.append(f"📈 播放 +{v:,}" if v > 0 else f"📉 播放 {v:,}")
                if agg_delta["like_count"]:
                    v = agg_delta["like_count"]
                    summary_parts.append(f"👍 点赞 +{v:,}" if v > 0 else f"👎 点赞 {v:,}")
                summary = " · ".join(summary_parts)
                summary += f" | ⏱ {elapsed_str}"

                status.update(label=summary, state="complete")
                timing_ph.markdown(
                    f'<div style="color:#00FF88;font-size:0.85rem;padding:0.2rem 0;font-family:monospace;">'
                    f'✅ 采集完成 · 总耗时 {elapsed_str}</div>',
                    unsafe_allow_html=True,
                )

                with st.expander("📜 详细日志", expanded=False):
                    st.markdown(
                        f"<div style='height:200px;overflow-y:auto;font-size:0.8rem;font-family:monospace;"
                        f"background:#0D0D1A;border-radius:6px;padding:0.5rem;margin:0.5rem 0;'>"
                        + "<br>".join(progress_lines[-50:])
                        + f"<br>{summary}"
                        + "</div>",
                        unsafe_allow_html=True,
                    )

                if tm:
                    tm.execution_logs.insert(0, {
                        "task_key": "task_daily_crawl",
                        "task_name": "每日数据采集",
                        "status": "success",
                        "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "detail": f"采集 {saved} 个视频 · ⏱{elapsed_str}",
                    })
            except Exception as e:
                status.update(label=f"❌ 采集失败: {e}", state="error")
                with st.expander("📜 详细日志", expanded=False):
                    st.markdown(
                        f'<div style="height:200px;overflow-y:auto;font-size:0.8rem;font-family:monospace;'
                        f'background:#0D0D1A;border-radius:6px;padding:0.5rem;margin:0.5rem 0;">'
                        + "<br>".join(progress_lines[-30:])
                        + f'<br><span style="color:#FF4444;">❌ 采集失败: {e}</span>'
                        + "</div>",
                        unsafe_allow_html=True,
                    )
                if tm:
                    tm.execution_logs.insert(0, {
                        "task_key": "task_daily_crawl",
                        "task_name": "每日数据采集",
                        "status": "failed",
                        "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "detail": str(e),
                    })

    if hot_clicked:
        if tm:
            tm.run_once("task_hot_tracking")
            st.toast("🔥 热门追踪任务已启动（后台运行）")
            st.rerun()
    if analysis_clicked:
        if tm:
            tm.run_once("task_sentiment")
            st.toast("📊 分析任务已启动（后台运行）")
            st.rerun()
    if topic_clicked:
        if tm:
            tm.run_once("task_topic_mining")
            st.toast("💡 话题挖掘任务已启动（后台运行）")
            st.rerun()
    if insight_clicked:
        if tm:
            tm.run_once("task_insight_report")
            st.toast("📊 洞察简报任务已启动（后台运行）")
            st.rerun()
    if prediction_clicked:
        if tm:
            tm.run_once("task_prediction")
            st.toast("🚀 爆款预测任务已启动（后台运行）")
            st.rerun()
    if report_clicked:
        if tm:
            tm.run_once("task_weekly_report")
            st.toast("📝 周报生成任务已启动（后台运行）")
            st.rerun()

    # ── 报告管理 ──
    st.markdown("---")
    st.markdown(
        '<div style="color:#E0E0E0;font-size:1rem;font-weight:500;margin-bottom:0.5rem;">📄 已生成的报告</div>',
        unsafe_allow_html=True,
    )

    reports = list_reports(10)
    if reports:
        st.markdown(
            '<div class="card" style="padding:0.3rem 1rem;">',
            unsafe_allow_html=True,
        )
        for r in reports:
            cols = st.columns([0.1, 3, 1.2, 1])
            with cols[1]:
                st.markdown(
                    f'<div style="padding:0.4rem 0;color:#CCC;font-size:0.85rem;">'
                    f'📄 {r["name"]}</div>',
                    unsafe_allow_html=True,
                )
            with cols[2]:
                st.markdown(
                    f'<div style="padding:0.4rem 0;color:#666;font-size:0.78rem;text-align:right;">'
                    f'🕐 {r["mtime"]}</div>',
                    unsafe_allow_html=True,
                )
            with cols[3]:
                with open(r["path"], "r", encoding="utf-8") as f:
                    content = f.read()
                st.download_button(
                    "⬇ 下载",
                    data=content,
                    file_name=r["name"],
                    mime="text/markdown",
                    key=f"dl_{r['name']}",
                    use_container_width=True,
                )
        st.markdown("</div>", unsafe_allow_html=True)
    else:
        st.markdown(
            '<div class="card" style="text-align:center;padding:1rem 0;color:#555;font-size:0.85rem;">'
            '暂无已生成的报告，运行「生成周报」后自动出现</div>',
            unsafe_allow_html=True,
        )
