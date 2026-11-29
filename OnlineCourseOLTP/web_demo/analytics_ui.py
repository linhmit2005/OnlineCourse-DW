import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

PLOT_CONFIG = {"displayModeBar": False, "responsive": True}

ACCENT_BLUE = "#2563EB"
ACCENT_GREEN = "#10B981"
ACCENT_PURPLE = "#6366F1"
ACCENT_AMBER = "#F59E0B"
ACCENT_RED = "#EF4444"
TEXT_DARK = "#0F172A"
TEXT_MUTED = "#64748B"
GRID_COLOR = "#E2E8F0"


# ==============================================================================
# CÁC HÀM TIỆN ÍCH CHUNG (TRUY VẤN, CHUẨN HÓA, ĐỊNH DẠNG BIỂU ĐỒ & THẺ KPI)
# ==============================================================================
@st.cache_data(ttl=300, show_spinner=False)
def _query_dw_df(_run_query, dw_db: str, sql: str, params: tuple = ()) -> pd.DataFrame:
    """Thực thi truy vấn trên Data Warehouse và trả về DataFrame có cache."""
    rows = _run_query(sql, params, dw_db)
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows)


def _to_num(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Ép kiểu số an toàn cho các cột đo lường."""
    out = df.copy()
    for c in cols:
        if c in out.columns:
            out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0)
    return out


def _pick_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    """Tìm tên cột phù hợp theo danh sách ứng viên (không phân biệt hoa thường)."""
    lower_map = {c.lower(): c for c in df.columns}
    for cand in candidates:
        if cand.lower() in lower_map:
            return lower_map[cand.lower()]
    return None


def _style_fig(fig: go.Figure, title: str = "", height: int = 380, show_legend: bool = True) -> go.Figure:
    """Áp dụng phong cách thống nhất cho toàn bộ biểu đồ Plotly."""
    fig.update_layout(
        title=dict(
            text=title,
            font=dict(size=15, color=TEXT_DARK, family="Inter, Segoe UI, sans-serif"),
            x=0,
            xanchor="left",
            pad=dict(b=10),
        )
        if title
        else None,
        height=height,
        margin=dict(l=16, r=16, t=48 if title else 20, b=16),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Segoe UI, sans-serif", size=12, color=TEXT_DARK),
        showlegend=show_legend,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            title=None,
        ),
        hoverlabel=dict(bgcolor="#FFFFFF", font_size=12, font_color=TEXT_DARK),
    )
    fig.update_xaxes(showgrid=False, linecolor=GRID_COLOR, tickfont=dict(color=TEXT_MUTED))
    fig.update_yaxes(showgrid=True, gridcolor=GRID_COLOR, zeroline=False, tickfont=dict(color=TEXT_MUTED))
    return fig


def _render_kpi_cards(items: list[dict]) -> None:
    """Hiển thị dãy thẻ KPI với viền màu phía trên."""
    cols = st.columns(len(items))
    for col, item in zip(cols, items):
        color = item.get("color", ACCENT_BLUE)
        with col:
            st.markdown(
                f"""
                <div style="
                    background: #FFFFFF;
                    border: 1px solid #E2E8F0;
                    border-top: 3px solid {color};
                    border-radius: 12px;
                    padding: 16px 18px;
                    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
                    margin-bottom: 14px;
                ">
                    <div style="font-size: 0.85rem; color: {TEXT_MUTED}; font-weight: 500;">
                        {item['label']}
                    </div>
                    <div style="font-size: 1.7rem; font-weight: 700; color: {TEXT_DARK}; margin: 4px 0 2px 0; line-height: 1.2;">
                        {item['value']}
                    </div>
                    <div style="font-size: 0.8rem; color: {TEXT_MUTED};">
                        {item.get('sub', '')}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def _render_section_header(title: str, subtitle: str, refresh_key: str) -> None:
    """Tiêu đề mục báo cáo kèm nút làm mới cache."""
    col_h1, col_h2 = st.columns([4.5, 1])
    with col_h1:
        st.markdown(
            f"""
            <div style="margin-bottom: 10px;">
                <div style="font-size: 1.25rem; font-weight: 700; color: {TEXT_DARK};">{title}</div>
                <div style="font-size: 0.9rem; color: {TEXT_MUTED};">{subtitle}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col_h2:
        if st.button("🔄 Cập nhật", key=refresh_key, use_container_width=True):
            st.cache_data.clear()
            st.rerun()


def _shorten(text: str, max_len: int = 38) -> str:
    s = str(text or "")
    return s if len(s) <= max_len else s[: max_len - 1] + "…"


# ==============================================================================
# 1. BÁO CÁO PHÂN HỆ HỌC VIÊN
# ==============================================================================
def render_student_analytics(user_id: str, run_query, dw_db: str) -> None:
    _render_section_header(
        "Kết quả học tập của tôi",
        "Tổng hợp thời lượng xem bài giảng và điểm số trên các khóa học đã tham gia",
        refresh_key=f"btn_refresh_student_{user_id}",
    )

    df = _query_dw_df(
        run_query,
        dw_db,
        "SELECT * FROM rpt.vw_UserCourse_Progress WHERE UserId = ?;",
        (user_id,),
    )

    if df.empty:
        st.info("Chưa có dữ liệu tiến độ học tập cho tài khoản này trong hệ thống báo cáo.")
        return

    c_cid = _pick_col(df, ["CourseId"])
    c_cname = _pick_col(df, ["CourseName"])
    c_vviews = _pick_col(df, ["VideoSegments", "VideoViews", "TotalVideoSegments", "WatchCount"])
    c_wmin = _pick_col(df, ["WatchMinutes", "TotalWatchMinutes"])
    c_speed = _pick_col(df, ["AvgSpeed", "AvgWatchSpeed"])
    c_subs = _pick_col(df, ["Submissions", "TotalSubmissions"])
    c_corr = _pick_col(df, ["CorrectSubmissions", "CorrectCount", "TotalCorrect"])
    c_acc = _pick_col(df, ["AccuracyRatePct", "AccuracyPct"])
    c_score = _pick_col(df, ["AvgScore"])

    num_cols = [c for c in [c_vviews, c_wmin, c_speed, c_subs, c_corr, c_acc, c_score] if c]
    df = _to_num(df, num_cols)

    total_courses = int(df[c_cid].nunique()) if c_cid else len(df)
    total_views = int(df[c_vviews].sum()) if c_vviews else 0
    total_watch = float(df[c_wmin].sum()) if c_wmin else 0.0
    total_subs = int(df[c_subs].sum()) if c_subs else 0

    if c_corr:
        total_corr = int(df[c_corr].sum())
    elif c_subs and c_acc:
        total_corr = int(round((df[c_subs] * df[c_acc] / 100.0).sum()))
    else:
        total_corr = 0

    overall_acc = (total_corr * 100.0 / total_subs) if total_subs > 0 else 0.0
    if c_score and c_subs and total_subs > 0:
        overall_score = float((df[c_score] * df[c_subs]).sum() / total_subs)
    elif c_score:
        active_scores = df[df[c_score] > 0][c_score]
        overall_score = float(active_scores.mean()) if not active_scores.empty else 0.0
    else:
        overall_score = 0.0

    _render_kpi_cards(
        [
            {
                "label": "Khóa học đã tham gia",
                "value": f"{total_courses:,}",
                "sub": "Đang theo học",
                "color": ACCENT_BLUE,
            },
            {
                "label": "Thời lượng xem bài giảng",
                "value": f"{total_watch:,.1f} phút",
                "sub": f"{total_views:,} lượt xem",
                "color": ACCENT_GREEN,
            },
            {
                "label": "Bài tập đã hoàn thành",
                "value": f"{total_subs:,}",
                "sub": f"{total_corr:,} câu trả lời đúng",
                "color": ACCENT_PURPLE,
            },
            {
                "label": "Tỷ lệ làm đúng",
                "value": f"{overall_acc:.1f}%",
                "sub": f"Điểm trung bình: {overall_score:.2f}",
                "color": ACCENT_AMBER,
            },
        ]
    )

    col_c1, col_c2 = st.columns(2)

    with col_c1:
        vid_df = df[df[c_wmin] > 0].copy() if c_wmin else pd.DataFrame()
        if vid_df.empty:
            st.info("Chưa có thời lượng xem video nào được ghi nhận.")
        else:
            vid_df["ShortCourse"] = vid_df[c_cname].apply(_shorten) if c_cname else vid_df[c_cid]
            vid_df = vid_df.sort_values(c_wmin, ascending=True).tail(10)
            fig_v = px.bar(
                vid_df,
                x=c_wmin,
                y="ShortCourse",
                orientation="h",
                color_discrete_sequence=[ACCENT_BLUE],
                labels={c_wmin: "Phút xem", "ShortCourse": ""},
                text=vid_df[c_wmin].map(lambda v: f"{v:,.1f}"),
            )
            fig_v.update_traces(textposition="outside", cliponaxis=False)
            st.plotly_chart(
                _style_fig(fig_v, "Thời lượng xem bài giảng theo khóa học (phút)", height=340, show_legend=False),
                use_container_width=True,
                config=PLOT_CONFIG,
            )

    with col_c2:
        prob_df = df[df[c_subs] > 0].copy() if c_subs else pd.DataFrame()
        if prob_df.empty or not c_acc:
            st.info("Chưa có lượt nộp bài tập nào được ghi nhận.")
        else:
            prob_df["ShortCourse"] = prob_df[c_cname].apply(_shorten) if c_cname else prob_df[c_cid]
            prob_df = prob_df.sort_values(c_acc, ascending=True).tail(10)
            fig_p = px.bar(
                prob_df,
                x=c_acc,
                y="ShortCourse",
                orientation="h",
                color_discrete_sequence=[ACCENT_GREEN],
                labels={c_acc: "Tỷ lệ đúng (%)", "ShortCourse": ""},
                text=prob_df[c_acc].map(lambda v: f"{v:.1f}%"),
            )
            fig_p.update_traces(textposition="outside", cliponaxis=False)
            fig_p.update_xaxes(range=[0, 112])
            st.plotly_chart(
                _style_fig(fig_p, "Tỷ lệ làm đúng bài tập theo khóa học (%)", height=340, show_legend=False),
                use_container_width=True,
                config=PLOT_CONFIG,
            )

    st.markdown("<div style='height: 8px;'></div>", unsafe_allow_html=True)
    st.markdown(f"<div style='font-size: 1.05rem; font-weight: 700; color: {TEXT_DARK}; margin-bottom: 8px;'>Chi tiết từng khóa học</div>", unsafe_allow_html=True)

    table_cols = []
    rename_map = {}
    mapping_spec = [
        (c_cid, "Mã khóa học"),
        (c_cname, "Tên khóa học"),
        (c_vviews, "Lượt xem video"),
        (c_wmin, "Thời lượng xem (phút)"),
        (c_speed, "Tốc độ xem TB"),
        (c_subs, "Lượt nộp bài"),
        (c_corr, "Số câu đúng"),
        (c_acc, "Tỷ lệ đúng (%)"),
        (c_score, "Điểm trung bình"),
    ]
    for col_name, vi_label in mapping_spec:
        if col_name and col_name in df.columns:
            table_cols.append(col_name)
            rename_map[col_name] = vi_label

    display_df = df[table_cols].copy()
    if c_wmin in display_df.columns:
        display_df[c_wmin] = display_df[c_wmin].round(2)
    if c_speed in display_df.columns:
        display_df[c_speed] = display_df[c_speed].round(2)
    if c_acc in display_df.columns:
        display_df[c_acc] = display_df[c_acc].round(1)
    if c_score in display_df.columns:
        display_df[c_score] = display_df[c_score].round(2)

    if c_wmin and c_subs:
        display_df = display_df.sort_values([c_wmin, c_subs], ascending=False)

    st.dataframe(display_df.rename(columns=rename_map), use_container_width=True, hide_index=True)


# ==============================================================================
# 2. BÁO CÁO PHÂN HỆ GIẢNG VIÊN
# ==============================================================================
def render_teacher_analytics(teacher_id: str, run_query, dw_db: str) -> None:
    _render_section_header(
        "Thống kê lớp học & bài giảng",
        "Theo dõi lượt đăng ký, mức độ xem video và hiệu quả làm bài tập theo từng khóa học và chương",
        refresh_key=f"btn_refresh_teacher_{teacher_id}",
    )

    scope = st.radio(
        "Phạm vi khóa học",
        ["Khóa học của tôi", "Toàn bộ khóa học trên hệ thống"],
        horizontal=True,
        key=f"teacher_scope_{teacher_id}",
    )

    if scope == "Khóa học của tôi":
        df_courses = _query_dw_df(
            run_query,
            dw_db,
            """
            SELECT DISTINCT
                v.CourseId,
                v.CourseName,
                v.TotalEnrollments,
                v.TotalWatchMinutes,
                v.TotalSubmissions,
                v.AccuracyRatePct,
                v.AvgScore
            FROM rpt.vw_Course_DrillAcross v
            JOIN gold.DimCourse dc ON v.CourseId = dc.CourseId
            JOIN gold.BridgeCourseTeacher bct ON dc.CourseKey = bct.CourseKey
            JOIN gold.DimTeacher dt ON bct.TeacherKey = dt.TeacherKey
            WHERE dt.TeacherId = ?
            ORDER BY v.TotalWatchMinutes DESC, v.TotalSubmissions DESC, v.TotalEnrollments DESC;
            """,
            (teacher_id,),
        )
    else:
        df_courses = _query_dw_df(
            run_query,
            dw_db,
            """
            SELECT TOP 200
                CourseId,
                CourseName,
                TotalEnrollments,
                TotalWatchMinutes,
                TotalSubmissions,
                AccuracyRatePct,
                AvgScore
            FROM rpt.vw_Course_DrillAcross
            WHERE TotalWatchMinutes > 0 OR TotalSubmissions > 0
            ORDER BY (TotalWatchMinutes + TotalSubmissions) DESC;
            """,
        )

    if df_courses.empty:
        st.info("Chưa có dữ liệu khóa học phù hợp trong phạm vi đang chọn. Bạn có thể chuyển sang **Toàn bộ khóa học trên hệ thống** để xem báo cáo mẫu.")
        return

    df_courses = _to_num(
        df_courses,
        ["TotalEnrollments", "TotalWatchMinutes", "TotalSubmissions", "AccuracyRatePct", "AvgScore"],
    )

    course_options = {
        f"{r['CourseName']} ({r['CourseId']})": r["CourseId"]
        for _, r in df_courses.iterrows()
    }

    col_f1, col_f2 = st.columns([2, 1])
    with col_f1:
        sel_course_label = st.selectbox(
            "Chọn khóa học",
            list(course_options.keys()),
            key=f"teacher_course_{teacher_id}_{scope}",
        )
    sel_cid = course_options[sel_course_label]
    course_row = df_courses[df_courses["CourseId"] == sel_cid].iloc[0]

    df_content = _query_dw_df(
        run_query,
        dw_db,
        "SELECT * FROM rpt.vw_CourseContent_DrillDown WHERE CourseId = ?;",
        (sel_cid,),
    )

    if not df_content.empty and "Chapter" in df_content.columns:
        df_content["Chapter"] = (
            df_content["Chapter"].fillna("Chưa phân chương").astype(str).replace("", "Chưa phân chương")
        )
        chapters = ["Tất cả các chương"] + sorted(df_content["Chapter"].unique().tolist())
    else:
        chapters = ["Tất cả các chương"]

    with col_f2:
        sel_chapter = st.selectbox(
            "Lọc theo chương",
            chapters,
            key=f"teacher_chap_{teacher_id}_{sel_cid}",
        )

    sub_count = int(course_row["TotalSubmissions"])
    _render_kpi_cards(
        [
            {
                "label": "Học viên đăng ký",
                "value": f"{int(course_row['TotalEnrollments']):,}",
                "sub": f"Mã khóa: {sel_cid}",
                "color": ACCENT_BLUE,
            },
            {
                "label": "Tổng thời lượng xem",
                "value": f"{float(course_row['TotalWatchMinutes']):,.1f} phút",
                "sub": "Từ toàn bộ học viên",
                "color": ACCENT_GREEN,
            },
            {
                "label": "Tổng lượt nộp bài",
                "value": f"{sub_count:,}",
                "sub": "Lượt làm bài tập",
                "color": ACCENT_PURPLE,
            },
            {
                "label": "Tỷ lệ làm đúng",
                "value": f"{float(course_row['AccuracyRatePct']):.1f}%" if sub_count > 0 else "—",
                "sub": f"Điểm TB: {float(course_row['AvgScore']):.2f}" if sub_count > 0 else "Chưa có lượt nộp bài",
                "color": ACCENT_AMBER,
            },
        ]
    )

    if df_content.empty:
        st.info("Khóa học này chưa có dữ liệu tương tác chi tiết ở cấp bài giảng / bài tập.")
        return

    df_content = _to_num(
        df_content,
        ["InteractionCount", "UniqueLearners", "WatchMinutes", "AvgSpeed", "AccuracyRatePct", "AvgAttempts"],
    )

    if sel_chapter != "Tất cả các chương":
        df_fil = df_content[df_content["Chapter"] == sel_chapter].copy()
    else:
        df_fil = df_content.copy()

    if df_fil.empty:
        st.info("Không có nội dung tương tác trong chương đã chọn.")
        return

    type_lower = df_fil["ContentType"].fillna("").astype(str).str.lower()
    vid_mask = type_lower.str.contains("video|bài giảng|lecture|segment")
    prob_mask = type_lower.str.contains("bài tập|trắc nghiệm|prob|ex|quiz|exercise")

    df_vid = df_fil[vid_mask & (df_fil["WatchMinutes"] > 0)].copy()
    df_prob = df_fil[prob_mask & (df_fil["InteractionCount"] > 0)].copy()

    def _make_label(row):
        name = str(row.get("ContentName") or "").strip()
        cid = str(row.get("ContentId") or "").strip()
        return _shorten(name if name else cid, 34)

    col_t1, col_t2 = st.columns(2)
    with col_t1:
        if df_vid.empty:
            st.info("Chưa có lượt xem video trong phạm vi đang chọn.")
        else:
            top_vid = (
                df_vid.sort_values("WatchMinutes", ascending=False)
                .head(10)
                .sort_values("WatchMinutes", ascending=True)
            )
            top_vid["Label"] = top_vid.apply(_make_label, axis=1)
            fig_tv = px.bar(
                top_vid,
                x="WatchMinutes",
                y="Label",
                orientation="h",
                color_discrete_sequence=[ACCENT_BLUE],
                labels={"WatchMinutes": "Phút xem", "Label": ""},
                text=top_vid["WatchMinutes"].map(lambda v: f"{v:,.1f}"),
            )
            fig_tv.update_traces(textposition="outside", cliponaxis=False)
            st.plotly_chart(
                _style_fig(fig_tv, "Bài giảng được xem nhiều nhất (phút)", height=350, show_legend=False),
                use_container_width=True,
                config=PLOT_CONFIG,
            )

    with col_t2:
        if df_prob.empty:
            st.info("Chưa có lượt nộp bài tập trong phạm vi đang chọn.")
        else:
            hard_prob = (
                df_prob.sort_values(["AccuracyRatePct", "InteractionCount"], ascending=[True, False])
                .head(10)
                .sort_values("AccuracyRatePct", ascending=False)
            )
            hard_prob["Label"] = hard_prob.apply(_make_label, axis=1)
            fig_tp = px.bar(
                hard_prob,
                x="AccuracyRatePct",
                y="Label",
                orientation="h",
                color_discrete_sequence=[ACCENT_RED],
                labels={"AccuracyRatePct": "Tỷ lệ đúng (%)", "Label": ""},
                text=hard_prob["AccuracyRatePct"].map(lambda v: f"{v:.1f}%"),
            )
            fig_tp.update_traces(textposition="outside", cliponaxis=False)
            fig_tp.update_xaxes(range=[0, 112])
            st.plotly_chart(
                _style_fig(fig_tp, "Bài tập có tỷ lệ làm đúng thấp nhất (%)", height=350, show_legend=False),
                use_container_width=True,
                config=PLOT_CONFIG,
            )

    st.markdown(
        f"<div style='font-size: 1.05rem; font-weight: 700; color: {TEXT_DARK}; margin: 8px 0;'>Chi tiết nội dung bài giảng & bài tập</div>",
        unsafe_allow_html=True,
    )

    tbl_fil = df_fil.sort_values(["InteractionCount", "WatchMinutes"], ascending=False).copy()
    tbl_fil["WatchMinutes"] = tbl_fil["WatchMinutes"].round(2)
    tbl_fil["AvgSpeed"] = tbl_fil["AvgSpeed"].round(2)
    tbl_fil["AccuracyRatePct"] = tbl_fil["AccuracyRatePct"].round(1)
    tbl_fil["AvgAttempts"] = tbl_fil["AvgAttempts"].round(2)

    st.dataframe(
        tbl_fil[
            [
                "Chapter",
                "ContentType",
                "ContentId",
                "ContentName",
                "InteractionCount",
                "UniqueLearners",
                "WatchMinutes",
                "AccuracyRatePct",
                "AvgAttempts",
            ]
        ].rename(
            columns={
                "Chapter": "Chương",
                "ContentType": "Loại nội dung",
                "ContentId": "Mã nội dung",
                "ContentName": "Tên bài giảng / Câu hỏi",
                "InteractionCount": "Lượt tương tác",
                "UniqueLearners": "Học viên",
                "WatchMinutes": "Phút xem",
                "AccuracyRatePct": "Tỷ lệ đúng (%)",
                "AvgAttempts": "Số lần thử TB",
            }
        ),
        use_container_width=True,
        hide_index=True,
    )


# ==============================================================================
# 3. BÁO CÁO PHÂN HỆ QUẢN TRỊ VIÊN
# ==============================================================================
def render_admin_analytics(run_query, dw_db: str) -> None:
    _render_section_header(
        "Tổng quan hoạt động đào tạo",
        "Theo dõi quy mô ghi danh, mức độ tương tác bài giảng và chất lượng học tập toàn hệ thống",
        refresh_key="btn_refresh_admin_dw",
    )

    df_course = _query_dw_df(
        run_query,
        dw_db,
        """
        SELECT CourseId, CourseName, TotalEnrollments, TotalWatchMinutes,
               TotalSubmissions, AccuracyRatePct, AvgScore
        FROM rpt.vw_Course_DrillAcross;
        """,
    )

    if not df_course.empty:
        df_course = _to_num(
            df_course,
            ["TotalEnrollments", "TotalWatchMinutes", "TotalSubmissions", "AccuracyRatePct", "AvgScore"],
        )
        tot_enroll = int(df_course["TotalEnrollments"].sum())
        tot_watch = float(df_course["TotalWatchMinutes"].sum())
        tot_subs = int(df_course["TotalSubmissions"].sum())
        weighted_acc = (
            float((df_course["AccuracyRatePct"] * df_course["TotalSubmissions"]).sum() / tot_subs)
            if tot_subs > 0
            else 0.0
        )
        active_courses = int(((df_course["TotalWatchMinutes"] > 0) | (df_course["TotalSubmissions"] > 0)).sum())

        _render_kpi_cards(
            [
                {
                    "label": "Tổng lượt đăng ký",
                    "value": f"{tot_enroll:,}",
                    "sub": f"Trên {len(df_course):,} khóa học",
                    "color": ACCENT_BLUE,
                },
                {
                    "label": "Tổng thời lượng xem video",
                    "value": f"{tot_watch:,.0f} phút",
                    "sub": f"{active_courses:,} khóa có tương tác",
                    "color": ACCENT_GREEN,
                },
                {
                    "label": "Tổng lượt nộp bài tập",
                    "value": f"{tot_subs:,}",
                    "sub": "Các khóa đã ánh xạ nội dung",
                    "color": ACCENT_PURPLE,
                },
                {
                    "label": "Tỷ lệ làm đúng trung bình",
                    "value": f"{weighted_acc:.1f}%",
                    "sub": "Tính theo trọng số lượt nộp",
                    "color": ACCENT_AMBER,
                },
            ]
        )

    sub_t1, sub_t2, sub_t3 = st.tabs([
        "📅 Hoạt động theo thời gian",
        "🏫 Theo trường & lĩnh vực",
        "🏆 Xếp hạng khóa học",
    ])

    # --------------------------------------------------------------------------
    # SUB-TAB 1: HOẠT ĐỘNG THEO THỜI GIAN
    # --------------------------------------------------------------------------
    with sub_t1:
        df_time = _query_dw_df(run_query, dw_db, "SELECT * FROM rpt.vw_Time_DrillDown;")
        if df_time.empty:
            st.info("Chưa có dữ liệu hoạt động theo thời gian.")
        else:
            c_date = _pick_col(df_time, ["FullDate", "CalendarDate", "EventDate", "DateValue"])
            c_year = _pick_col(df_time, ["CalendarYear", "Year", "YearNum"])
            c_qtr = _pick_col(df_time, ["CalendarQuarter", "Quarter", "QuarterNum"])
            c_mon = _pick_col(df_time, ["CalendarMonth", "Month", "MonthNum"])
            c_wknd = _pick_col(df_time, ["IsWeekend", "WeekendFlag"])
            c_enr = _pick_col(df_time, ["TotalEnrollments", "Enrollments", "EnrollmentCount"])
            c_wmin = _pick_col(df_time, ["TotalWatchMinutes", "WatchMinutes"])
            c_sub = _pick_col(df_time, ["TotalSubmissions", "Submissions", "SubmissionCount"])

            df_time = _to_num(df_time, [c for c in [c_year, c_qtr, c_mon, c_enr, c_wmin, c_sub] if c])
            if c_date:
                df_time[c_date] = pd.to_datetime(df_time[c_date], errors="coerce")

            col_t1, col_t2, col_t3 = st.columns(3)
            with col_t1:
                granularity = st.selectbox(
                    "Xem theo",
                    ["Năm", "Quý", "Tháng", "Ngày"],
                    index=2,
                    key="adm_time_gran",
                )
            with col_t2:
                years = sorted(df_time[c_year].dropna().astype(int).unique().tolist()) if c_year else []
                year_opts = ["Tất cả các năm"] + [str(y) for y in years]
                sel_year = st.selectbox("Chọn năm", year_opts, key="adm_time_year")
            with col_t3:
                t_metrics = {}
                if c_enr:
                    t_metrics[c_enr] = "Lượt đăng ký"
                if c_wmin:
                    t_metrics[c_wmin] = "Phút xem video"
                if c_sub:
                    t_metrics[c_sub] = "Lượt nộp bài"
                sel_t_metric = st.selectbox(
                    "Chỉ tiêu hiển thị",
                    list(t_metrics.keys()),
                    format_func=lambda x: t_metrics[x],
                    key="adm_time_metric",
                )

            df_t_fil = df_time.copy()
            if sel_year != "Tất cả các năm" and c_year:
                df_t_fil = df_t_fil[df_t_fil[c_year] == int(sel_year)]

            if df_t_fil.empty:
                st.info("Không có dữ liệu trong khoảng thời gian đã chọn.")
            else:
                if granularity == "Năm" and c_year:
                    df_t_fil["Period"] = df_t_fil[c_year].astype(int).astype(str)
                    df_t_fil["SortKey"] = df_t_fil[c_year].astype(int)
                elif granularity == "Quý" and c_year and c_qtr:
                    df_t_fil["Period"] = df_t_fil[c_year].astype(int).astype(str) + "-Q" + df_t_fil[c_qtr].astype(int).astype(str)
                    df_t_fil["SortKey"] = df_t_fil[c_year].astype(int) * 10 + df_t_fil[c_qtr].astype(int)
                elif granularity == "Tháng" and c_year and c_mon:
                    df_t_fil["Period"] = (
                        df_t_fil[c_year].astype(int).astype(str)
                        + "-"
                        + df_t_fil[c_mon].astype(int).astype(str).str.zfill(2)
                    )
                    df_t_fil["SortKey"] = df_t_fil[c_year].astype(int) * 100 + df_t_fil[c_mon].astype(int)
                elif c_date:
                    df_t_fil["Period"] = df_t_fil[c_date].dt.strftime("%Y-%m-%d")
                    df_t_fil["SortKey"] = df_t_fil[c_date]
                else:
                    df_t_fil["Period"] = df_t_fil.index.astype(str)
                    df_t_fil["SortKey"] = df_t_fil.index

                agg_cols = [c for c in [c_enr, c_wmin, c_sub] if c]
                grouped = (
                    df_t_fil.groupby(["SortKey", "Period"], as_index=False)[agg_cols]
                    .sum()
                    .sort_values("SortKey")
                )

                if granularity == "Ngày" and len(grouped) > 90:
                    grouped = grouped.tail(90)

                metric_title = t_metrics[sel_t_metric]
                if len(grouped) <= 18:
                    fig_time = px.bar(
                        grouped,
                        x="Period",
                        y=sel_t_metric,
                        color_discrete_sequence=[ACCENT_BLUE],
                        labels={"Period": granularity, sel_t_metric: metric_title},
                        text=grouped[sel_t_metric].map(lambda v: f"{v:,.0f}"),
                    )
                    fig_time.update_traces(textposition="outside", cliponaxis=False)
                else:
                    fig_time = px.area(
                        grouped,
                        x="Period",
                        y=sel_t_metric,
                        color_discrete_sequence=[ACCENT_BLUE],
                        labels={"Period": granularity, sel_t_metric: metric_title},
                    )
                    fig_time.update_traces(mode="lines+markers", marker=dict(size=5))

                st.plotly_chart(
                    _style_fig(fig_time, f"Xu hướng {metric_title.lower()} theo {granularity.lower()}", height=370, show_legend=False),
                    use_container_width=True,
                    config=PLOT_CONFIG,
                )

                if c_wknd and c_enr and c_wmin and c_sub:
                    df_wk = df_t_fil.copy()
                    df_wk["DayGroup"] = df_wk[c_wknd].apply(
                        lambda v: "Cuối tuần" if str(v).lower() in ("1", "true", "yes") else "Ngày thường"
                    )
                    wk_agg = df_wk.groupby("DayGroup", as_index=False)[[c_enr, c_wmin, c_sub]].mean()
                    wk_agg = wk_agg.set_index("DayGroup").reindex(["Ngày thường", "Cuối tuần"]).fillna(0).reset_index()

                    fig_wk = make_subplots(
                        rows=1,
                        cols=3,
                        subplot_titles=("Đăng ký TB / ngày", "Phút xem TB / ngày", "Nộp bài TB / ngày"),
                    )
                    colors_wk = [ACCENT_BLUE, ACCENT_GREEN]
                    for idx, col_m in enumerate([c_enr, c_wmin, c_sub], start=1):
                        fig_wk.add_trace(
                            go.Bar(
                                x=wk_agg["DayGroup"],
                                y=wk_agg[col_m],
                                marker_color=colors_wk,
                                text=wk_agg[col_m].map(lambda v: f"{v:,.1f}"),
                                textposition="outside",
                                showlegend=False,
                            ),
                            row=1,
                            col=idx,
                        )
                    st.plotly_chart(
                        _style_fig(fig_wk, "So sánh mức độ học tập trung bình giữa Ngày thường và Cuối tuần", height=320, show_legend=False),
                        use_container_width=True,
                        config=PLOT_CONFIG,
                    )

    # --------------------------------------------------------------------------
    # SUB-TAB 2: THEO TRƯỜNG & LĨNH VỰC
    # --------------------------------------------------------------------------
    with sub_t2:
        df_sf = _query_dw_df(
            run_query,
            dw_db,
            """
            SELECT SchoolName, FieldName, CourseId, CourseName,
                   TotalEnrollments, TotalWatchMinutes, TotalSubmissions, AccuracyRatePct, AvgScore
            FROM rpt.vw_SchoolField_Summary;
            """,
        )
        if df_sf.empty:
            st.info("Chưa có dữ liệu thống kê theo trường và lĩnh vực.")
        else:
            df_sf = _to_num(
                df_sf,
                ["TotalEnrollments", "TotalWatchMinutes", "TotalSubmissions", "AccuracyRatePct", "AvgScore"],
            )

            col_s1, col_s2, col_s3 = st.columns(3)
            with col_s1:
                schools_opt = ["Tất cả trường"] + sorted(df_sf["SchoolName"].dropna().unique().tolist())
                sel_school = st.selectbox("Trường đào tạo", schools_opt, key="adm_sf_school")

            sf_fil = df_sf if sel_school == "Tất cả trường" else df_sf[df_sf["SchoolName"] == sel_school]
            with col_s2:
                fields_opt = ["Tất cả lĩnh vực"] + sorted(sf_fil["FieldName"].dropna().unique().tolist())
                sel_field = st.selectbox("Lĩnh vực", fields_opt, key="adm_sf_field")

            if sel_field != "Tất cả lĩnh vực":
                sf_fil = sf_fil[sf_fil["FieldName"] == sel_field]

            metric_map = {
                "Tổng lượt đăng ký": ("TotalEnrollments", "#2563EB", ",.0f"),
                "Tổng phút xem video": ("TotalWatchMinutes", "#0EA5E9", ",.1f"),
                "Tổng lượt nộp bài": ("TotalSubmissions", "#10B981", ",.0f"),
            }
            with col_s3:
                sel_metric_label = st.selectbox("Thống kê theo", list(metric_map.keys()), key="adm_sf_metric")

            metric_col, bar_color, num_fmt = metric_map[sel_metric_label]

            c_left, c_right = st.columns(2)

            with c_left:
                school_agg = (
                    sf_fil.drop_duplicates(subset=["SchoolName", "CourseId"])
                    .groupby("SchoolName", as_index=False)[metric_col]
                    .sum()
                )
                school_agg = school_agg[school_agg[metric_col] > 0].nlargest(10, metric_col)
                if not school_agg.empty:
                    fig_sch = px.bar(
                        school_agg,
                        x=metric_col,
                        y="SchoolName",
                        orientation="h",
                        text=metric_col,
                        color_discrete_sequence=[bar_color],
                        labels={"SchoolName": "", metric_col: sel_metric_label},
                    )
                    fig_sch.update_traces(
                        texttemplate=f"%{{text:{num_fmt}}}",
                        textposition="outside",
                        cliponaxis=False,
                    )
                    fig_sch.update_yaxes(categoryorder="total ascending")
                    st.plotly_chart(
                        _style_fig(fig_sch, f"Top 10 Trường đào tạo ({sel_metric_label})", height=400, show_legend=False),
                        use_container_width=True,
                        config=PLOT_CONFIG,
                    )
                else:
                    st.info("Không có dữ liệu trường đào tạo cho bộ lọc hiện tại.")

            with c_right:
                field_agg = (
                    sf_fil.drop_duplicates(subset=["FieldName", "CourseId"])
                    .groupby("FieldName", as_index=False)[metric_col]
                    .sum()
                )
                field_agg = field_agg[field_agg[metric_col] > 0].nlargest(10, metric_col)
                if not field_agg.empty:
                    fig_fld = px.bar(
                        field_agg,
                        x=metric_col,
                        y="FieldName",
                        orientation="h",
                        text=metric_col,
                        color_discrete_sequence=["#6366F1"],
                        labels={"FieldName": "", metric_col: sel_metric_label},
                    )
                    fig_fld.update_traces(
                        texttemplate=f"%{{text:{num_fmt}}}",
                        textposition="outside",
                        cliponaxis=False,
                    )
                    fig_fld.update_yaxes(categoryorder="total ascending")
                    st.plotly_chart(
                        _style_fig(fig_fld, f"Top 10 Lĩnh vực ({sel_metric_label})", height=400, show_legend=False),
                        use_container_width=True,
                        config=PLOT_CONFIG,
                    )
                else:
                    st.info("Không có dữ liệu lĩnh vực cho bộ lọc hiện tại.")

            tbl_df = sf_fil[
                (sf_fil["TotalWatchMinutes"] > 0) | (sf_fil["TotalSubmissions"] > 0)
            ].sort_values(["TotalWatchMinutes", "TotalSubmissions"], ascending=False).head(30).copy()

            if not tbl_df.empty:
                tbl_df["TotalWatchMinutes"] = tbl_df["TotalWatchMinutes"].round(2)
                tbl_df["AccuracyDisplay"] = tbl_df.apply(
                    lambda r: f"{r['AccuracyRatePct']:.1f}%" if r["TotalSubmissions"] > 0 else "—",
                    axis=1,
                )
                tbl_df["ScoreDisplay"] = tbl_df.apply(
                    lambda r: f"{r['AvgScore']:.2f}" if r["TotalSubmissions"] > 0 else "—",
                    axis=1,
                )
                st.dataframe(
                    tbl_df[
                        [
                            "SchoolName",
                            "FieldName",
                            "CourseId",
                            "CourseName",
                            "TotalEnrollments",
                            "TotalWatchMinutes",
                            "TotalSubmissions",
                            "AccuracyDisplay",
                            "ScoreDisplay",
                        ]
                    ].rename(
                        columns={
                            "SchoolName": "Trường đào tạo",
                            "FieldName": "Lĩnh vực",
                            "CourseId": "Mã khóa",
                            "CourseName": "Tên khóa học",
                            "TotalEnrollments": "Tổng đăng ký",
                            "TotalWatchMinutes": "Phút xem",
                            "TotalSubmissions": "Lượt nộp",
                            "AccuracyDisplay": "Tỷ lệ đúng",
                            "ScoreDisplay": "Điểm TB",
                        }
                    ),
                    use_container_width=True,
                    hide_index=True,
                )

    # --------------------------------------------------------------------------
    # SUB-TAB 3: XẾP HẠNG KHÓA HỌC
    # --------------------------------------------------------------------------
    with sub_t3:
        if df_course.empty:
            st.info("Chưa có dữ liệu xếp hạng khóa học.")
        else:
            df_valid = df_course[
                df_course["CourseName"].notna() & (df_course["CourseName"].astype(str).str.strip() != "")
            ].copy()

            rank_map = {
                "Tổng lượt đăng ký": ("TotalEnrollments", ACCENT_BLUE, ",.0f"),
                "Tổng phút xem video": ("TotalWatchMinutes", "#0EA5E9", ",.1f"),
                "Tổng lượt nộp bài": ("TotalSubmissions", ACCENT_GREEN, ",.0f"),
            }

            col_r1, col_r2 = st.columns([2, 1])
            with col_r1:
                sel_rank_label = st.selectbox("Xếp hạng theo", list(rank_map.keys()), key="adm_rank_metric")
            with col_r2:
                top_n = st.slider("Số lượng khóa học hiển thị", min_value=5, max_value=20, value=10, key="adm_rank_topn")

            rank_col, rank_color, rank_fmt = rank_map[sel_rank_label]
            top_df = df_valid[df_valid[rank_col] > 0].nlargest(top_n, rank_col).copy()

            c_left, c_right = st.columns(2)
            with c_left:
                if not top_df.empty:
                    top_df["ShortCourse"] = top_df["CourseName"].apply(_shorten)
                    fig_bar = px.bar(
                        top_df,
                        x=rank_col,
                        y="ShortCourse",
                        orientation="h",
                        text=rank_col,
                        color_discrete_sequence=[rank_color],
                        labels={"ShortCourse": "", rank_col: sel_rank_label},
                    )
                    fig_bar.update_traces(
                        texttemplate=f"%{{text:{rank_fmt}}}",
                        textposition="outside",
                        cliponaxis=False,
                    )
                    fig_bar.update_yaxes(categoryorder="total ascending")
                    st.plotly_chart(
                        _style_fig(fig_bar, f"Top {top_n} khóa học theo {sel_rank_label.lower()}", height=420, show_legend=False),
                        use_container_width=True,
                        config=PLOT_CONFIG,
                    )
                else:
                    st.info("Không có dữ liệu xếp hạng cho chỉ tiêu này.")

            with c_right:
                bubble_df = df_valid[
                    (df_valid["TotalWatchMinutes"] > 0) & (df_valid["TotalSubmissions"] > 0)
                ].copy()
                if not bubble_df.empty:
                    bubble_df["BubbleSize"] = bubble_df["TotalEnrollments"].clip(lower=1)
                    fig_scat = px.scatter(
                        bubble_df,
                        x="TotalWatchMinutes",
                        y="AccuracyRatePct",
                        size="BubbleSize",
                        size_max=45,
                        hover_name="CourseName",
                        hover_data={
                            "CourseId": True,
                            "TotalEnrollments": ":,",
                            "TotalWatchMinutes": ":,.1f",
                            "TotalSubmissions": ":,",
                            "AccuracyRatePct": ":.1f",
                            "AvgScore": ":.2f",
                            "BubbleSize": False,
                        },
                        color_discrete_sequence=[ACCENT_PURPLE],
                        labels={
                            "TotalWatchMinutes": "Tổng phút xem video",
                            "AccuracyRatePct": "Tỷ lệ làm đúng (%)",
                            "TotalEnrollments": "Tổng đăng ký",
                            "TotalSubmissions": "Lượt nộp",
                            "AvgScore": "Điểm TB",
                        },
                    )
                    fig_scat.update_traces(marker=dict(opacity=0.75, line=dict(width=1, color="#FFFFFF")))
                    st.plotly_chart(
                        _style_fig(
                            fig_scat,
                            "Tương quan thời lượng xem video và tỷ lệ làm đúng (cỡ bóng = lượt đăng ký)",
                            height=420,
                            show_legend=False,
                        ),
                        use_container_width=True,
                        config=PLOT_CONFIG,
                    )
                else:
                    st.info("Chưa đủ dữ liệu tương quan video và bài tập.")

            if rank_col != "TotalEnrollments" and not top_df.empty:
                st.markdown("#### Bảng tổng hợp khóa học nổi bật")
                tbl_top = top_df.copy()
                tbl_top["TotalWatchMinutes"] = tbl_top["TotalWatchMinutes"].round(2)
                tbl_top["AccuracyDisplay"] = tbl_top.apply(
                    lambda r: f"{r['AccuracyRatePct']:.1f}%" if r["TotalSubmissions"] > 0 else "—",
                    axis=1,
                )
                tbl_top["ScoreDisplay"] = tbl_top.apply(
                    lambda r: f"{r['AvgScore']:.2f}" if r["TotalSubmissions"] > 0 else "—",
                    axis=1,
                )
                st.dataframe(
                    tbl_top[
                        [
                            "CourseId",
                            "CourseName",
                            "TotalEnrollments",
                            "TotalWatchMinutes",
                            "TotalSubmissions",
                            "AccuracyDisplay",
                            "ScoreDisplay",
                        ]
                    ].rename(
                        columns={
                            "CourseId": "Mã khóa",
                            "CourseName": "Tên khóa học",
                            "TotalEnrollments": "Tổng đăng ký",
                            "TotalWatchMinutes": "Phút xem",
                            "TotalSubmissions": "Lượt nộp",
                            "AccuracyDisplay": "Tỷ lệ đúng",
                            "ScoreDisplay": "Điểm TB",
                        }
                    ),
                    use_container_width=True,
                    hide_index=True,
                )


render_user_analytics = render_student_analytics