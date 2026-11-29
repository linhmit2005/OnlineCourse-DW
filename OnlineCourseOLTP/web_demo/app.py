import os
import json
import time
from datetime import datetime
from pathlib import Path

import pyodbc
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from analytics_ui import (
    render_user_analytics,
    render_teacher_analytics,
    render_admin_analytics,
)

# ==============================================================================
# 1. CẤU HÌNH ĐƯỜNG DẪN & COMPONENT
# ==============================================================================
OLTP_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DW_ROOT = PROJECT_ROOT / "OnlineCourseDW"


RAW_DIR = DW_ROOT / "data" / "raw"
LOAD_BRONZE_SCRIPT = DW_ROOT / "scripts" / "load_bronze.py"
VIDEO_TRACKER_DIR = Path(__file__).resolve().parent / "video_tracker"
video_tracker_component = components.declare_component("video_tracker", path=str(VIDEO_TRACKER_DIR))

# ==============================================================================
# 2. CẤU HÌNH KẾT NỐI CƠ SỞ DỮ LIỆU
# ==============================================================================
SERVER = os.getenv("SQL_SERVER", "172.17.89.76,1433")  # Thay đổi theo host:port của SQL Server
OLTP_DB = os.getenv("OLTP_DATABASE", "OnlineCourseOLTP")
DW_DB = os.getenv("SQL_DATABASE", "OnlineCourseDW")
DRIVER = os.getenv("SQL_DRIVER", "ODBC Driver 17 for SQL Server")
SQL_USERNAME = os.getenv("SQL_USERNAME", "<Tai khoan cua ban>")  # Thay đổi theo username của SQL Server
SQL_PASSWORD = os.getenv("SQL_PASSWORD", "<Mat khau cua ban>")  # Thay đổi theo password của SQL Server


def get_conn(db_name=OLTP_DB):
    conn_str = (
        f"DRIVER={{{DRIVER}}};SERVER={SERVER};DATABASE={db_name};"
        f"UID={SQL_USERNAME};PWD={SQL_PASSWORD};"
        "Encrypt=yes;TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str)


def run_query(sql, params=(), db_name=OLTP_DB, fetch=True):
    conn = get_conn(db_name)
    cur = conn.cursor()
    cur.execute(sql, params)
    if fetch:
        cols = [c[0] for c in cur.description] if cur.description else []
        rows = [dict(zip(cols, r)) for r in cur.fetchall()] if cols else []
        conn.close()
        return rows
    else:
        conn.commit()
        conn.close()


# ==============================================================================
# 3. CẤU HÌNH TRANG & GIAO DIỆN CSS
# ==============================================================================
st.set_page_config(page_title="EduLearn - Nền tảng học trực tuyến", layout="wide", page_icon="🎓")

st.markdown("""
<style>
    .stApp {
        background-color: #F8FAFC;
        font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
        color: #1E293B;
    }
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header[data-testid="stHeader"] {background-color: rgba(248, 250, 252, 0.8);}

    section[data-testid="stSidebar"] {
        background-color: #FFFFFF;
        border-right: 1px solid #E2E8F0;
    }
    section[data-testid="stSidebar"] .block-container {
        padding-top: 2rem;
    }

    .page-header {
        background: linear-gradient(135deg, #1E40AF 0%, #3B82F6 100%);
        padding: 1.6rem 2rem;
        border-radius: 14px;
        color: #FFFFFF;
        margin-bottom: 1.5rem;
        box-shadow: 0 4px 14px rgba(37, 99, 235, 0.15);
    }
    .page-header h1 {
        color: #FFFFFF !important;
        font-size: 1.75rem !important;
        font-weight: 700 !important;
        margin: 0 !important;
        padding: 0 !important;
    }
    .page-header p {
        color: #DBEAFE;
        font-size: 0.95rem;
        margin: 0.35rem 0 0 0;
    }

    .ui-card {
        background-color: #FFFFFF;
        padding: 1.5rem;
        border-radius: 12px;
        border: 1px solid #E2E8F0;
        box-shadow: 0 1px 4px rgba(15, 23, 42, 0.04);
        margin-bottom: 1.2rem;
    }

    h2, h3 {
        color: #0F172A !important;
        font-weight: 600 !important;
    }
    h3 {
        font-size: 1.15rem !important;
        margin-bottom: 0.8rem !important;
    }

    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
        background-color: #FFFFFF;
        padding: 6px;
        border-radius: 10px;
        border: 1px solid #E2E8F0;
        margin-bottom: 1rem;
    }
    .stTabs [data-baseweb="tab"] {
        height: 40px;
        border-radius: 8px;
        padding: 0 18px;
        font-weight: 500;
        font-size: 0.92rem;
        color: #475569;
    }
    .stTabs [aria-selected="true"] {
        background-color: #EFF6FF !important;
        color: #2563EB !important;
        font-weight: 600 !important;
    }
    .stTabs [data-baseweb="tab-highlight"] {
        display: none;
    }

    .stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {
        background-color: #2563EB;
        color: #FFFFFF;
        border: none;
        border-radius: 8px;
        padding: 0.5rem 1.25rem;
        font-weight: 600;
        font-size: 0.92rem;
        transition: all 0.2s ease;
    }
    .stButton > button[kind="primary"]:hover, .stFormSubmitButton > button[kind="primary"]:hover {
        background-color: #1D4ED8;
        box-shadow: 0 3px 10px rgba(37, 99, 235, 0.25);
    }

    [data-testid="stForm"] {
        background-color: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1.25rem 1.5rem;
        box-shadow: 0 1px 4px rgba(15, 23, 42, 0.04);
    }

    [data-testid="stDataFrame"] {
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        overflow: hidden;
    }

    .brand-box {
        display: flex;
        align-items: center;
        gap: 10px;
        padding-bottom: 1rem;
        margin-bottom: 1rem;
        border-bottom: 1px solid #E2E8F0;
    }
    .brand-title {
        font-size: 1.35rem;
        font-weight: 800;
        color: #1E40AF;
        letter-spacing: -0.5px;
    }
    .brand-sub {
        font-size: 0.78rem;
        color: #64748B;
    }
</style>
""", unsafe_allow_html=True)

with st.sidebar:
    st.markdown("""
        <div class="brand-box">
            <div style="font-size: 2rem;">🎓</div>
            <div>
                <div class="brand-title">EduLearn</div>
                <div class="brand-sub">Nền tảng học trực tuyến</div>
            </div>
        </div>
    """, unsafe_allow_html=True)

    role = st.radio(
        "Vai trò truy cập",
        ["Học viên", "Giảng viên", "Quản trị viên"],
        label_visibility="collapsed",
    )

today_str = datetime.now().strftime("%Y-%m-%d")

# ==============================================================================
# PHÂN HỆ 1: HỌC VIÊN
# ==============================================================================
if role == "Học viên":
    st.markdown("""
        <div class="page-header">
            <h1>Không gian học tập</h1>
            <p>Khám phá khóa học, theo dõi bài giảng và hoàn thành bài tập của bạn</p>
        </div>
    """, unsafe_allow_html=True)

    users = run_query("""
        SELECT TOP 100 UserId, UserName, SchoolName, Gender, YearOfBirth
        FROM dbo.Users
        ORDER BY UpdatedAt DESC, UserId;
    """)
    if not users:
        st.warning("Chưa có dữ liệu học viên.")
        st.stop()

    user_options = {
        f"{u['UserName']} ({u['UserId']}) — {u['SchoolName'] or 'Chưa cập nhật trường'}": u
        for u in users
    }
    col_u_sel, _ = st.columns([1.2, 1])
    with col_u_sel:
        selected_label = st.selectbox("Tài khoản học viên", list(user_options.keys()))
    curr_user = user_options[selected_label]
    uid = curr_user["UserId"]

    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "📚 Khóa học",
        "🎬 Bài giảng video",
        "📝 Bài tập trắc nghiệm",
        "👤 Hồ sơ cá nhân",
        "📊 Tiến độ học tập",
    ])

    # --- Tab 1: Khóa học ---
    with tab1:
        st.subheader("Danh sách khóa học")
        courses = run_query("""
            WITH TeacherList AS (
                SELECT ct.CourseId,
                       STRING_AGG(CAST(COALESCE(NULLIF(LTRIM(RTRIM(t.NameEnglish)), ''), t.TeacherName) AS NVARCHAR(MAX)), N', ') AS Teachers
                FROM dbo.CourseTeachers ct
                JOIN dbo.Teachers t ON ct.TeacherId = t.TeacherId
                GROUP BY ct.CourseId
            ),
            SchoolList AS (
                SELECT cs.CourseId,
                       STRING_AGG(CAST(COALESCE(NULLIF(LTRIM(RTRIM(s.NameEnglish)), ''), s.SchoolName) AS NVARCHAR(MAX)), N', ') AS Schools
                FROM dbo.CourseSchools cs
                JOIN dbo.Schools s ON cs.SchoolId = s.SchoolId
                GROUP BY cs.CourseId
            ),
            FieldList AS (
                SELECT cf.CourseId,
                       STRING_AGG(CAST(f.FieldName AS NVARCHAR(MAX)), N', ') AS Fields
                FROM dbo.CourseFields cf
                JOIN dbo.Fields f ON cf.FieldId = f.FieldId
                GROUP BY cf.CourseId
            )
            SELECT
                c.CourseId AS [Mã khóa học],
                c.CourseName AS [Tên khóa học],
                COALESCE(fl.Fields, N'Chưa phân loại') AS [Lĩnh vực],
                COALESCE(tl.Teachers, N'Chưa cập nhật') AS [Giảng viên],
                COALESCE(sl.Schools, N'Chưa cập nhật') AS [Trường đào tạo]
            FROM dbo.Courses c
            LEFT JOIN TeacherList tl ON c.CourseId = tl.CourseId
            LEFT JOIN SchoolList sl ON c.CourseId = sl.CourseId
            LEFT JOIN FieldList fl ON c.CourseId = fl.CourseId
            ORDER BY c.UpdatedAt DESC, c.CourseId;
        """)
        st.dataframe(pd.DataFrame(courses), use_container_width=True, height=300, hide_index=True)

        if courses:
            st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)
            col_c1, col_c2 = st.columns([3, 1])
            course_map = {f"{c['Tên khóa học']} ({c['Mã khóa học']}) — {c['Giảng viên']}": c["Mã khóa học"] for c in courses}
            with col_c1:
                chosen_course = st.selectbox("Chọn khóa học muốn đăng ký", list(course_map.keys()))
            with col_c2:
                st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                if st.button("Đăng ký ngay", type="primary", use_container_width=True):
                    cid = course_map[chosen_course]
                    existed = run_query(
                        "SELECT COUNT(*) AS cnt FROM dbo.Enrollments WHERE UserId = ? AND CourseId = ?;",
                        (uid, cid),
                    )[0]["cnt"]
                    if existed > 0:
                        st.info("Bạn đã đăng ký khóa học này trước đó.")
                    else:
                        run_query(
                            "INSERT INTO dbo.Enrollments (UserId, CourseId, EnrollmentAt) VALUES (?, ?, SYSUTCDATETIME());",
                            (uid, cid),
                            fetch=False,
                        )
                        st.success("Đăng ký khóa học thành công!")

    # --- Tab 2: Bài giảng video ---
    with tab2:
        st.subheader("Xem bài giảng")

        enrolled_courses = run_query("""
            SELECT DISTINCT c.CourseId, c.CourseName
            FROM dbo.Enrollments e
            JOIN dbo.Courses c ON e.CourseId = c.CourseId
            WHERE e.UserId = ?
            ORDER BY c.CourseName;
        """, (uid,))

        if not enrolled_courses:
            st.info("Bạn chưa đăng ký khóa học nào. Vui lòng chuyển sang mục **Khóa học** để đăng ký trước khi xem bài giảng.")
        else:
            filter_options = {"Tất cả khóa học đã đăng ký": None}
            for c in enrolled_courses:
                filter_options[f"{c['CourseName']} ({c['CourseId']})"] = c["CourseId"]

            col_f1, col_f2 = st.columns([1, 1.5])
            with col_f1:
                selected_course_label = st.selectbox("Chọn khóa học", list(filter_options.keys()))
                selected_cid = filter_options[selected_course_label]

            if selected_cid:
                videos = run_query("""
                    SELECT r.ResourceId, r.ResourceName, r.CourseId, c.CourseName
                    FROM dbo.CourseResources r
                    JOIN dbo.Courses c ON r.CourseId = c.CourseId
                    WHERE r.ResourceType = 'video' AND r.CourseId = ?
                    ORDER BY r.Chapter, r.ResourceName;
                """, (selected_cid,))
            else:
                videos = run_query("""
                    SELECT r.ResourceId, r.ResourceName, r.CourseId, c.CourseName
                    FROM dbo.CourseResources r
                    JOIN dbo.Courses c ON r.CourseId = c.CourseId
                    JOIN dbo.Enrollments e ON e.CourseId = c.CourseId
                    WHERE r.ResourceType = 'video' AND e.UserId = ?
                    ORDER BY c.CourseName, r.Chapter, r.ResourceName;
                """, (uid,))

            if videos:
                vid_map = {f"{v['CourseName']} — {v['ResourceName']} ({v['ResourceId']})": v for v in videos}
                with col_f2:
                    sel_vid_label = st.selectbox("Chọn bài giảng", list(vid_map.keys()))
                sel_vid = vid_map[sel_vid_label]

                col_v1, col_v2 = st.columns([2, 1])
                with col_v1:
                    event_data = video_tracker_component(key=f"player_{uid}_{sel_vid['ResourceId']}")

                with col_v2:
                    st.markdown(f"""
                        <div class="ui-card">
                            <div style="font-size: 0.82rem; color: #64748B; text-transform: uppercase; font-weight: 600;">Thông tin bài học</div>
                            <div style="font-size: 1.05rem; font-weight: 600; color: #0F172A; margin: 6px 0;">{sel_vid['ResourceName']}</div>
                            <div style="font-size: 0.9rem; color: #475569;">Khóa học: <b>{sel_vid['CourseName']}</b></div>
                        </div>
                    """, unsafe_allow_html=True)

                    event_dir = RAW_DIR / f"batch_{today_str}"
                    video_file = event_dir / "user-video_part.json"

                    if "last_logged_event" not in st.session_state:
                        st.session_state.last_logged_event = None

                    if event_data and event_data != st.session_state.last_logged_event:
                        st.session_state.last_logged_event = event_data
                        event_dir.mkdir(parents=True, exist_ok=True)

                        click_payload = {
                            "user_id": uid,
                            "seq": [
                                {
                                    "video_id": sel_vid["ResourceId"],
                                    "segment": [
                                        {
                                            "start_point": event_data["start_point"],
                                            "end_point": event_data["end_point"],
                                            "speed": event_data["speed"],
                                            "local_start_time": event_data["local_start_time"],
                                        }
                                    ],
                                }
                            ],
                        }
                        with open(video_file, "a", encoding="utf-8") as f:
                            f.write(json.dumps(click_payload, ensure_ascii=False) + "\n")

                        st.toast(f"Đã lưu tiến độ học ({event_data['start_point']}s – {event_data['end_point']}s)", icon="✅")
            else:
                st.info("Khóa học này hiện chưa có bài giảng video nào.")

    # --- Tab 3: Bài tập trắc nghiệm ---
    with tab3:
        st.subheader("Làm bài tập")

        enrolled_for_prob = run_query("""
            SELECT DISTINCT c.CourseId, c.CourseName
            FROM dbo.Enrollments e
            JOIN dbo.Courses c ON e.CourseId = c.CourseId
            WHERE e.UserId = ?
            ORDER BY c.CourseName;
        """, (uid,))

        if not enrolled_for_prob:
            st.info("Bạn chưa đăng ký khóa học nào. Vui lòng chuyển sang mục **Khóa học** để đăng ký trước khi làm bài tập.")
        else:
            p_course_map = {f"{c['CourseName']} ({c['CourseId']})": c["CourseId"] for c in enrolled_for_prob}
            col_pf1, col_pf2 = st.columns([1.4, 1])

            with col_pf1:
                sel_p_course_name = st.selectbox(
                    "Chọn khóa học",
                    list(p_course_map.keys()),
                    key=f"prob_course_{uid}",
                )
            sel_p_cid = p_course_map[sel_p_course_name]

            course_probs = run_query("""
                SELECT
                    p.ProblemId,
                    p.Question,
                    p.CorrectAns,
                    COALESCE(NULLIF(LTRIM(RTRIM(cr.Chapter)), ''), N'Chưa phân chương') AS Chapter,
                    cr.ResourceName AS ExerciseName,
                    c.CourseName
                FROM dbo.Problems p
                JOIN dbo.CourseResources cr ON p.ExerciseId = cr.ResourceId
                JOIN dbo.Courses c ON cr.CourseId = c.CourseId
                WHERE c.CourseId = ?
                ORDER BY cr.Chapter, cr.ResourceName, p.ProblemId;
            """, (sel_p_cid,))

            if not course_probs:
                with col_pf2:
                    st.selectbox("Chọn chương", ["Không có dữ liệu"], disabled=True, key=f"prob_ch_empty_{uid}")
                st.info(f"Khóa học **{sel_p_course_name}** hiện chưa có bài tập trắc nghiệm nào.")
            else:
                chapters = ["Tất cả các chương"] + sorted(list({p["Chapter"] for p in course_probs}))
                with col_pf2:
                    sel_chapter = st.selectbox("Chọn chương", chapters, key=f"prob_chapter_{uid}_{sel_p_cid}")

                filtered_probs = (
                    course_probs
                    if sel_chapter == "Tất cả các chương"
                    else [p for p in course_probs if p["Chapter"] == sel_chapter]
                )

                prob_map = {
                    f"[Chương {p['Chapter']}] {p['Question']}": p
                    for p in filtered_probs
                }
                sel_p_label = st.selectbox(
                    "Chọn câu hỏi",
                    list(prob_map.keys()),
                    key=f"prob_q_{uid}_{sel_p_cid}_{sel_chapter}",
                )
                sel_p = prob_map[sel_p_label]

                st.markdown(f"""
                    <div class="ui-card">
                        <div style="font-size: 0.85rem; color: #2563EB; font-weight: 600;">
                            {sel_p['CourseName']} &nbsp;•&nbsp; Chương {sel_p['Chapter']}
                        </div>
                        <div style="font-size: 1.05rem; font-weight: 600; color: #0F172A; margin-top: 6px;">
                            {sel_p['Question']}
                        </div>
                    </div>
                """, unsafe_allow_html=True)

                col_q1, col_q2 = st.columns([2, 1])
                with col_q1:
                    ans = st.radio("Đáp án của bạn", ["A", "B", "C", "D"], horizontal=True, key=f"prob_ans_{uid}")
                with col_q2:
                    attempts = st.number_input("Số lần làm bài", min_value=1, value=1, step=1, key=f"prob_att_{uid}")

                if st.button("Nộp bài", type="primary", key=f"prob_submit_{uid}"):
                    correct_ans = (sel_p["CorrectAns"] or "A").strip().upper()
                    is_correct = 1 if ans == correct_ans else 0
                    score = 10.0 if is_correct else 0.0
                    run_query("""
                        INSERT INTO dbo.ProblemSubmissions (UserId, ProblemId, IsCorrect, Attempts, Score, SubmitTime)
                        VALUES (?, ?, ?, ?, ?, SYSUTCDATETIME());
                    """, (uid, sel_p["ProblemId"], is_correct, attempts, score), fetch=False)

                    if is_correct == 1:
                        st.success(f"Chính xác! Điểm số của bạn: {score:.1f} / 10.0")
                    else:
                        st.error(f"Chưa chính xác. Đáp án đúng là {correct_ans}. Điểm số: {score:.1f} / 10.0")

            subs = run_query("""
                SELECT TOP 10
                    c.CourseName AS [Khóa học],
                    COALESCE(NULLIF(LTRIM(RTRIM(cr.Chapter)), ''), N'Chưa phân chương') AS [Chương],
                    s.ProblemId AS [Mã câu hỏi],
                    CASE WHEN s.IsCorrect = 1 THEN N'Đúng' ELSE N'Sai' END AS [Kết quả],
                    s.Score AS [Điểm số],
                    s.Attempts AS [Lần thử],
                    s.SubmitTime AS [Thời gian nộp]
                FROM dbo.ProblemSubmissions s
                JOIN dbo.Problems p ON s.ProblemId = p.ProblemId
                JOIN dbo.CourseResources cr ON p.ExerciseId = cr.ResourceId
                JOIN dbo.Courses c ON cr.CourseId = c.CourseId
                WHERE s.UserId = ?
                ORDER BY s.SubmitTime DESC;
            """, (uid,))
            if subs:
                st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)
                st.subheader("Lịch sử làm bài gần đây")
                st.dataframe(pd.DataFrame(subs), use_container_width=True, hide_index=True)

    # --- Tab 4: Hồ sơ cá nhân ---
    with tab4:
        st.subheader("Thông tin cá nhân")
        raw_yob = int(curr_user["YearOfBirth"] or 2002)
        safe_yob = max(1900, min(2026, raw_yob))
        safe_gender = int(curr_user["Gender"] or 0)
        if safe_gender not in (0, 1, 2):
            safe_gender = 0

        gender_labels = {0: "Khác", 1: "Nam", 2: "Nữ"}
        with st.form("user_self_edit_form"):
            col_f1, col_f2 = st.columns(2)
            with col_f1:
                st.text_input("Mã học viên", value=curr_user["UserId"], disabled=True)
                new_uname = st.text_input("Họ và tên", value=curr_user["UserName"])
                new_ugender = st.selectbox(
                    "Giới tính",
                    options=[0, 1, 2],
                    format_func=lambda x: gender_labels[x],
                    index=safe_gender,
                )
            with col_f2:
                new_uschool = st.text_input("Trường học", value=curr_user["SchoolName"] or "")
                new_uyob = st.number_input("Năm sinh", min_value=1900, max_value=2026, value=safe_yob)

            if st.form_submit_button("Lưu thay đổi", type="primary"):
                run_query("""
                    UPDATE dbo.Users
                    SET UserName = ?, Gender = ?, SchoolName = ?, YearOfBirth = ?, UpdatedAt = SYSUTCDATETIME()
                    WHERE UserId = ?;
                """, (new_uname, new_ugender, new_uschool, new_uyob, uid), fetch=False)
                st.success("Cập nhật thông tin thành công!")
                st.rerun()

    # --- Tab 5: Báo cáo tiến độ cá nhân (DW) ---
    with tab5:
        render_user_analytics(uid, run_query, DW_DB)

# ==============================================================================
# PHÂN HỆ 2: GIẢNG VIÊN
# ==============================================================================
elif role == "Giảng viên":
    st.markdown("""
        <div class="page-header">
            <h1>Không gian giảng dạy</h1>
            <p>Tạo mới khóa học, đăng tải bài giảng và quản lý hồ sơ giảng viên</p>
        </div>
    """, unsafe_allow_html=True)

    teachers = run_query("""
        SELECT TOP 100
            TeacherId,
            COALESCE(NULLIF(LTRIM(RTRIM(NameEnglish)), ''), TeacherName) AS DisplayName,
            JobTitle,
            OrganizationName,
            About
        FROM dbo.Teachers
        ORDER BY UpdatedAt DESC, TeacherId;
    """)
    if not teachers:
        st.warning("Chưa có dữ liệu giảng viên.")
        st.stop()

    t_options = {f"{t['DisplayName']} ({t['TeacherId']}) — {t['JobTitle'] or 'Giảng viên'}": t for t in teachers}
    col_t_sel, _ = st.columns([1.2, 1])
    with col_t_sel:
        curr_teacher = t_options[st.selectbox("Tài khoản giảng viên", list(t_options.keys()))]
    tid = curr_teacher["TeacherId"]

    t_tab1, t_tab2, t_tab3, t_tab4 = st.tabs([
        "➕ Tạo khóa học mới",
        "📹 Thêm bài giảng & bài tập",
        "🪪 Hồ sơ giảng viên",
        "📊 Phân tích giảng dạy",
    ])

    with t_tab1:
        st.subheader("Khởi tạo khóa học mới")
        schools = run_query("""
            SELECT SchoolId, COALESCE(NULLIF(LTRIM(RTRIM(NameEnglish)), ''), SchoolName) AS DisplaySchoolName
            FROM dbo.Schools ORDER BY DisplaySchoolName;
        """)
        school_map = {f"{s['DisplaySchoolName']} ({s['SchoolId']})": s["SchoolId"] for s in schools}

        all_teachers_map = {f"{t['DisplayName']} ({t['TeacherId']})": t["TeacherId"] for t in teachers}
        default_teacher_key = f"{curr_teacher['DisplayName']} ({curr_teacher['TeacherId']})"

        fields_rows = run_query("SELECT FieldName FROM dbo.Fields ORDER BY FieldName;")
        existing_fields = [f["FieldName"] for f in fields_rows]

        with st.form("create_course_form"):
            col_tc1, col_tc2 = st.columns(2)
            with col_tc1:
                c_id = st.text_input("Mã khóa học", value=f"C_WEB_{int(time.time()) % 100000}")
                c_name = st.text_input("Tên khóa học", value="Introduction to Data Warehousing and Business Intelligence")
                c_teachers = st.multiselect(
                    "Giảng viên phụ trách (chọn 1 hoặc nhiều)",
                    options=list(all_teachers_map.keys()),
                    default=[default_teacher_key] if default_teacher_key in all_teachers_map else [],
                )
            with col_tc2:
                c_schools = st.multiselect("Trường đào tạo (chọn 1 hoặc nhiều)", options=list(school_map.keys()))
                c_fields_sel = st.multiselect("Lĩnh vực sẵn có", options=existing_fields)
                c_fields_new = st.text_input("Thêm lĩnh vực mới (ngăn cách bằng dấu phẩy)", value="Computer Science")
            c_prereq = st.text_input("Yêu cầu tiên quyết", value="Basic SQL knowledge")
            c_about = st.text_area("Mô tả khóa học", value="Course covering data warehouse architecture, ETL pipelines, and OLAP analytics.")

            if st.form_submit_button("Tạo khóa học", type="primary"):
                existed_c = run_query("SELECT COUNT(*) AS cnt FROM dbo.Courses WHERE CourseId = ?;", (c_id,))[0]["cnt"]
                if existed_c > 0:
                    st.error(f"Mã khóa học `{c_id}` đã tồn tại.")
                else:
                    run_query("""
                        INSERT INTO dbo.Courses (CourseId, CourseName, Prerequisites, About, UpdatedAt)
                        VALUES (?, ?, ?, ?, SYSUTCDATETIME());
                    """, (c_id, c_name, c_prereq, c_about), fetch=False)

                    for t_label in c_teachers:
                        run_query("INSERT INTO dbo.CourseTeachers (CourseId, TeacherId) VALUES (?, ?);", (c_id, all_teachers_map[t_label]), fetch=False)

                    for s_label in c_schools:
                        run_query("INSERT INTO dbo.CourseSchools (CourseId, SchoolId) VALUES (?, ?);", (c_id, school_map[s_label]), fetch=False)

                    all_field_names = list(dict.fromkeys(
                        c_fields_sel + [x.strip() for x in c_fields_new.split(",") if x.strip()]
                    ))
                    for fname in all_field_names:
                        run_query("""
                            IF NOT EXISTS (SELECT 1 FROM dbo.Fields WHERE FieldName = ?)
                                INSERT INTO dbo.Fields (FieldName, UpdatedAt) VALUES (?, SYSUTCDATETIME());
                        """, (fname, fname), fetch=False)
                        fid = run_query("SELECT FieldId FROM dbo.Fields WHERE FieldName = ?;", (fname,))[0]["FieldId"]
                        run_query("INSERT INTO dbo.CourseFields (CourseId, FieldId) VALUES (?, ?);", (c_id, fid), fetch=False)

                    st.success(f"Đã tạo khóa học **{c_name}** thành công!")

    with t_tab2:
        st.subheader("Đăng tải nội dung khóa học")
        my_courses = run_query("""
            WITH TeacherList AS (
                SELECT ct.CourseId,
                       STRING_AGG(CAST(COALESCE(NULLIF(LTRIM(RTRIM(t.NameEnglish)), ''), t.TeacherName) AS NVARCHAR(MAX)), N', ') AS TeacherDisplay
                FROM dbo.CourseTeachers ct
                JOIN dbo.Teachers t ON ct.TeacherId = t.TeacherId
                GROUP BY ct.CourseId
            )
            SELECT c.CourseId, c.CourseName, COALESCE(tl.TeacherDisplay, N'') AS TeacherDisplay
            FROM dbo.Courses c
            LEFT JOIN TeacherList tl ON c.CourseId = tl.CourseId
            ORDER BY c.UpdatedAt DESC;
        """)
        if not my_courses:
            st.info("Chưa có khóa học nào. Vui lòng tạo khóa học trước.")
        else:
            mc_map = {f"{c['CourseName']} ({c['CourseId']}) — {c['TeacherDisplay']}": c["CourseId"] for c in my_courses}

            with st.form("add_res_form"):
                target_c = mc_map[st.selectbox("Thuộc khóa học", list(mc_map.keys()))]
                col_r1, col_r2, col_r3 = st.columns(3)
                with col_r1:
                    res_type = st.selectbox("Loại nội dung", ["video", "exercise"], format_func=lambda x: "Video bài giảng" if x == "video" else "Bài tập trắc nghiệm")
                with col_r2:
                    res_id = st.text_input("Mã nội dung", value=f"V_WEB_{int(time.time()) % 100000}")
                with col_r3:
                    chapter = st.text_input("Chương", value="1.1")
                res_name = st.text_input("Tiêu đề bài giảng / bài tập", value="Lesson 1: System Architecture Overview")

                if st.form_submit_button("Thêm vào khóa học", type="primary"):
                    existed_r = run_query("SELECT COUNT(*) AS cnt FROM dbo.CourseResources WHERE ResourceId = ?;", (res_id,))[0]["cnt"]
                    if existed_r > 0:
                        st.error(f"Mã nội dung `{res_id}` đã tồn tại.")
                    else:
                        run_query("""
                            INSERT INTO dbo.CourseResources (ResourceId, CourseId, ResourceType, ResourceName, Chapter, UpdatedAt)
                            VALUES (?, ?, ?, ?, ?, SYSUTCDATETIME());
                        """, (res_id, target_c, res_type, res_name, chapter), fetch=False)
                        run_query("UPDATE dbo.Courses SET UpdatedAt = SYSUTCDATETIME() WHERE CourseId = ?;", (target_c,), fetch=False)

                        if res_type == "exercise":
                            p_id = f"P_WEB_{int(time.time()) % 100000}"
                            run_query("""
                                INSERT INTO dbo.Problems (ProblemId, ExerciseId, Question, CorrectAns, UpdatedAt)
                                VALUES (?, ?, ?, 'A', SYSUTCDATETIME());
                            """, (p_id, res_id, f"Quiz Question: {res_name}"), fetch=False)

                        st.success("Đã thêm nội dung mới vào khóa học!")

    with t_tab3:
        st.subheader("Cập nhật hồ sơ giảng viên")
        with st.form("teacher_self_edit_form"):
            col_tf1, col_tf2 = st.columns(2)
            with col_tf1:
                st.text_input("Mã giảng viên", value=curr_teacher["TeacherId"], disabled=True)
                t_name = st.text_input("Họ và tên", value=curr_teacher["DisplayName"])
            with col_tf2:
                t_job = st.text_input("Chức danh", value=curr_teacher["JobTitle"] or "")
                t_org = st.text_input("Đơn vị công tác", value=curr_teacher["OrganizationName"] or "")
            t_about = st.text_area("Giới thiệu bản thân", value=curr_teacher["About"] or "")

            if st.form_submit_button("Lưu thay đổi", type="primary"):
                run_query("""
                    UPDATE dbo.Teachers
                    SET TeacherName = ?, NameEnglish = ?, JobTitle = ?, OrganizationName = ?, About = ?, UpdatedAt = SYSUTCDATETIME()
                    WHERE TeacherId = ?;
                """, (t_name, t_name, t_job, t_org, t_about, tid), fetch=False)
                st.success("Cập nhật hồ sơ giảng viên thành công!")
                st.rerun()

    # --- Tab 4: Phân tích giảng dạy (DW) ---
    with t_tab4:
        render_teacher_analytics(tid, run_query, DW_DB)

# ==============================================================================
# PHÂN HỆ 3: QUẢN TRỊ VIÊN
# ==============================================================================
elif role == "Quản trị viên":
    st.markdown("""
        <div class="page-header">
            <h1>Quản trị hệ thống</h1>
            <p>Quản lý tài khoản giảng viên, học viên và theo dõi hoạt động đào tạo</p>
        </div>
    """, unsafe_allow_html=True)

    adm_tab1, adm_tab2, adm_tab3 = st.tabs([
        "👨‍🏫 Giảng viên",
        "👨‍🎓 Học viên",
        "📈 Báo cáo hệ thống",
    ])

    # --- Admin Tab 1: Thêm mới Giảng viên ---
    with adm_tab1:
        st.subheader("Thêm mới giảng viên")
        with st.form("admin_create_teacher"):
            col_at1, col_at2 = st.columns(2)
            with col_at1:
                new_tid = st.text_input("Mã giảng viên", value=f"T_WEB_{int(time.time()) % 100000}")
                new_tname = st.text_input("Họ và tên", value="Nguyen Van An")
            with col_at2:
                new_tjob = st.text_input("Chức danh", value="Lecturer")
                new_torg = st.text_input("Đơn vị công tác", value="Posts and Telecommunications Institute of Technology")
            new_tabout = st.text_area("Giới thiệu", value="Lecturer at Faculty of Information Technology.")
            if st.form_submit_button("Tạo tài khoản giảng viên", type="primary"):
                try:
                    run_query("""
                        INSERT INTO dbo.Teachers (TeacherId, TeacherName, NameEnglish, JobTitle, OrganizationName, About, UpdatedAt)
                        VALUES (?, ?, ?, ?, ?, ?, SYSUTCDATETIME());
                    """, (new_tid, new_tname, new_tname, new_tjob, new_torg, new_tabout), fetch=False)
                    st.success(f"Đã thêm giảng viên **{new_tname}** thành công!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Không thể thêm giảng viên: {e}")

        st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)
        st.subheader("Danh sách giảng viên")
        search_t = st.text_input("Tìm kiếm giảng viên", placeholder="Nhập tên hoặc mã giảng viên...")
        t_list = run_query("""
            SELECT TOP 50
                TeacherId AS [Mã giảng viên],
                COALESCE(NULLIF(LTRIM(RTRIM(NameEnglish)), ''), TeacherName) AS [Họ và tên],
                JobTitle AS [Chức danh],
                OrganizationName AS [Đơn vị công tác]
            FROM dbo.Teachers
            WHERE TeacherId LIKE ? OR NameEnglish LIKE ? OR TeacherName LIKE ?
            ORDER BY UpdatedAt DESC;
        """, (f"%{search_t}%", f"%{search_t}%", f"%{search_t}%"))
        st.dataframe(pd.DataFrame(t_list), use_container_width=True, height=260, hide_index=True)

    # --- Admin Tab 2: Thêm mới Học viên ---
    with adm_tab2:
        st.subheader("Thêm mới học viên")
        gender_labels = {0: "Khác", 1: "Nam", 2: "Nữ"}
        with st.form("admin_create_user"):
            col_au1, col_au2 = st.columns(2)
            with col_au1:
                new_uid = st.text_input("Mã học viên", value=f"U_WEB_{int(time.time()) % 100000}")
                new_uname = st.text_input("Họ và tên", value="Nguyen Thi Ngoc Linh")
                new_ugender = st.selectbox("Giới tính", [0, 1, 2], format_func=lambda x: gender_labels[x], index=2)
            with col_au2:
                new_uschool = st.text_input("Trường học", value="Posts and Telecommunications Institute of Technology")
                new_uyob = st.number_input("Năm sinh", min_value=1900, max_value=2026, value=2005)
            if st.form_submit_button("Tạo tài khoản học viên", type="primary"):
                try:
                    run_query("""
                        INSERT INTO dbo.Users (UserId, UserName, Gender, SchoolName, YearOfBirth, UpdatedAt)
                        VALUES (?, ?, ?, ?, ?, SYSUTCDATETIME());
                    """, (new_uid, new_uname, new_ugender, new_uschool, new_uyob), fetch=False)
                    st.success(f"Đã thêm học viên **{new_uname}** thành công!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Không thể thêm học viên: {e}")

        st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)
        st.subheader("Danh sách học viên")
        search_u = st.text_input("Tìm kiếm học viên", placeholder="Nhập tên hoặc mã học viên...")
        u_list = run_query("""
            SELECT TOP 50
                UserId AS [Mã học viên],
                UserName AS [Họ và tên],
                CASE Gender WHEN 1 THEN N'Nam' WHEN 2 THEN N'Nữ' ELSE N'Khác' END AS [Giới tính],
                SchoolName AS [Trường học],
                YearOfBirth AS [Năm sinh]
            FROM dbo.Users
            WHERE UserId LIKE ? OR UserName LIKE ?
            ORDER BY UpdatedAt DESC;
        """, (f"%{search_u}%", f"%{search_u}%"))
        st.dataframe(pd.DataFrame(u_list), use_container_width=True, height=260, hide_index=True)


    # --- Admin Tab 3: Tổng quan hoạt động (DW) ---
    with adm_tab3:
        render_admin_analytics(run_query, DW_DB)