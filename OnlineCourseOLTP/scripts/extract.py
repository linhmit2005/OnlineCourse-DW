import os
import json
import argparse
from datetime import datetime
from pathlib import Path

import pyodbc

SERVER = os.getenv("SQL_SERVER", "host.docker.internal,1433")
OLTP_DB = os.getenv("OLTP_DATABASE", "OnlineCourseOLTP")
DRIVER = "ODBC Driver 18 for SQL Server" if "ODBC Driver 18 for SQL Server" in pyodbc.drivers() else "ODBC Driver 17 for SQL Server"
SQL_USERNAME = os.getenv("SQL_USERNAME", "<Tai khoan cua ban>")  # Thay đổi theo username của SQL Server
SQL_PASSWORD = os.getenv("SQL_PASSWORD", "<Mat khau cua ban>")  # Thay đổi theo password của SQL Server

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BASE_RAW_DIR = PROJECT_ROOT / "OnlineCourseDW" / "data" / "raw"
SEED_CUTOFF = "2020-01-01 00:00:01"
SEED_START = "2020-01-01 00:00:00"


def get_oltp_conn():
    conn_str = (
        f"DRIVER={{{DRIVER}}};SERVER={SERVER};DATABASE={OLTP_DB};"
        f"UID={SQL_USERNAME};PWD={SQL_PASSWORD};"
        "Encrypt=yes;TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str)


def extract_oltp_to_raw(target_date: str | None = None, include_seed: bool = False):
    if not target_date:
        target_date = datetime.now().strftime("%Y-%m-%d")

    cutoff_time = SEED_START if include_seed else SEED_CUTOFF
    op = ">=" if include_seed else ">"

    ref_dir = BASE_RAW_DIR / f"REF_{target_date}"
    event_dir = BASE_RAW_DIR / f"batch_{target_date}"
    ref_dir.mkdir(parents=True, exist_ok=True)
    event_dir.mkdir(parents=True, exist_ok=True)

    conn = get_oltp_conn()
    cursor = conn.cursor()
    exported_counts = {}

    # 1. Xuất Teachers mới/sửa -> teacher.json
    cursor.execute(f"""
        SELECT TeacherId, TeacherName, NameEnglish, JobTitle, OrganizationName, About
        FROM dbo.Teachers
        WHERE UpdatedAt {op} ?;
    """, (cutoff_time,))
    teachers = cursor.fetchall()
    if teachers:
        with open(ref_dir / "teacher.json", "w", encoding="utf-8") as f:
            for r in teachers:
                payload = {
                    "id": r.TeacherId,
                    "name": r.TeacherName,
                    "name_en": r.NameEnglish,
                    "job_title": r.JobTitle,
                    "org_name": r.OrganizationName,
                    "about": r.About,
                }
                f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        exported_counts["teacher.json"] = len(teachers)

    # 2. Xuất Users mới/sửa -> user_profiles.jsonl
    cursor.execute(f"""
        SELECT UserId, UserName, Gender, SchoolName, YearOfBirth
        FROM dbo.Users
        WHERE UpdatedAt {op} ?;
    """, (cutoff_time,))
    users = cursor.fetchall()
    if users:
        with open(ref_dir / "user_profiles.jsonl", "w", encoding="utf-8") as f:
            for r in users:
                payload = {
                    "id": r.UserId,
                    "name": r.UserName,
                    "gender": r.Gender,
                    "school": r.SchoolName,
                    "year_of_birth": r.YearOfBirth,
                }
                f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        exported_counts["user_profiles.jsonl"] = len(users)

    # 3. Xuất Schools mới/sửa -> school.json
    cursor.execute(f"""
        SELECT SchoolId, SchoolName, NameEnglish, Sign, Motto, About
        FROM dbo.Schools
        WHERE UpdatedAt {op} ?;
    """, (cutoff_time,))
    schools = cursor.fetchall()
    if schools:
        with open(ref_dir / "school.json", "w", encoding="utf-8") as f:
            for r in schools:
                payload = {
                    "id": r.SchoolId,
                    "name": r.SchoolName,
                    "name_en": r.NameEnglish,
                    "sign": r.Sign,
                    "motto": r.Motto,
                    "about": r.About,
                }
                f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        exported_counts["school.json"] = len(schools)

    # 4. Xuất Courses mới/sửa -> course.json + các bảng quan hệ 3NF (N-N)
    cursor.execute(f"""
        SELECT CourseId, CourseName, Prerequisites, About
        FROM dbo.Courses
        WHERE UpdatedAt {op} ?;
    """, (cutoff_time,))
    courses = cursor.fetchall()
    if courses:
        ct_lines, cs_lines, cf_lines = [], [], []
        with open(ref_dir / "course.json", "w", encoding="utf-8") as f_c:
            for r in courses:
                cursor.execute("""
                    SELECT ResourceId, ResourceType, ResourceName, Chapter
                    FROM dbo.CourseResources
                    WHERE CourseId = ?;
                """, (r.CourseId,))
                res_list = [
                    {
                        "resource_id": res.ResourceId,
                        "titles": ["default", res.ResourceType, res.ResourceName],
                        "chapter": res.Chapter or "1.1",
                    }
                    for res in cursor.fetchall()
                ]

                c_payload = {
                    "id": r.CourseId,
                    "name": r.CourseName,
                    "prerequisites": r.Prerequisites,
                    "about": r.About,
                    "resource": res_list,
                }
                f_c.write(json.dumps(c_payload, ensure_ascii=False) + "\n")

                cursor.execute("SELECT TeacherId FROM dbo.CourseTeachers WHERE CourseId = ?;", (r.CourseId,))
                for t in cursor.fetchall():
                    ct_lines.append(f"{r.CourseId}\t{t.TeacherId}\n")

                cursor.execute("SELECT SchoolId FROM dbo.CourseSchools WHERE CourseId = ?;", (r.CourseId,))
                for s in cursor.fetchall():
                    cs_lines.append(f"{r.CourseId}\t{s.SchoolId}\n")

                cursor.execute("""
                    SELECT f.FieldName
                    FROM dbo.CourseFields cf
                    JOIN dbo.Fields f ON cf.FieldId = f.FieldId
                    WHERE cf.CourseId = ?;
                """, (r.CourseId,))
                fields = [f.FieldName for f in cursor.fetchall()]
                if fields:
                    cf_lines.append(json.dumps({
                        "course_id": r.CourseId,
                        "course_name": r.CourseName,
                        "field": fields,
                    }, ensure_ascii=False) + "\n")

        if ct_lines:
            with open(ref_dir / "course-teacher.txt", "w", encoding="utf-8") as f:
                f.writelines(ct_lines)
        if cs_lines:
            with open(ref_dir / "course-school.txt", "w", encoding="utf-8") as f:
                f.writelines(cs_lines)
        if cf_lines:
            with open(ref_dir / "course-field.json", "w", encoding="utf-8") as f:
                f.writelines(cf_lines)

        exported_counts["course.json"] = len(courses)

    # 4b. Xuất quan hệ Exercise - Problem mới -> exercise-problem.txt
    cursor.execute(f"""
        SELECT ExerciseId, ProblemId
        FROM dbo.Problems
        WHERE UpdatedAt {op} ?;
    """, (cutoff_time,))
    ep_rows = cursor.fetchall()
    if ep_rows:
        with open(ref_dir / "exercise-problem.txt", "w", encoding="utf-8") as f:
            for r in ep_rows:
                f.write(f"{r.ExerciseId}\t{r.ProblemId}\n")
        exported_counts["exercise-problem.txt"] = len(ep_rows)

    # 5. Xuất Enrollments (Event) trong ngày -> user.json
    cursor.execute("""
        SELECT UserId, CourseId, EnrollmentAt
        FROM dbo.Enrollments
        WHERE CAST(EnrollmentAt AS DATE) = ?
        ORDER BY UserId, EnrollmentAt;
    """, (target_date,))
    enrolls = cursor.fetchall()
    if enrolls:
        user_map = {}
        for r in enrolls:
            user_map.setdefault(r.UserId, {"course_order": [], "enroll_time": []})
            raw_cid = str(r.CourseId).strip()
            numeric_cid = raw_cid[2:] if raw_cid.upper().startswith("C_") else raw_cid
            user_map[r.UserId]["course_order"].append(numeric_cid)
            user_map[r.UserId]["enroll_time"].append(r.EnrollmentAt.strftime("%Y-%m-%d %H:%M:%S"))

        with open(event_dir / "user.json", "w", encoding="utf-8") as f:
            for uid, data in user_map.items():
                payload = {
                    "id": uid,
                    "course_order": data["course_order"],
                    "enroll_time": data["enroll_time"],
                }
                f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        exported_counts["user.json (Enrollments)"] = len(enrolls)

    # 6. Xuất ProblemSubmissions (Event) trong ngày -> user-problem_part.json
    cursor.execute("""
        SELECT UserId, ProblemId, IsCorrect, Attempts, Score, SubmitTime
        FROM dbo.ProblemSubmissions
        WHERE CAST(SubmitTime AS DATE) = ?;
    """, (target_date,))
    subs = cursor.fetchall()
    if subs:
        with open(event_dir / "user-problem_part.json", "w", encoding="utf-8") as f:
            for idx, r in enumerate(subs, start=1):
                payload = {
                    "log_id": f"WEB_SUB_{target_date}_{idx}",
                    "user_id": r.UserId,
                    "problem_id": r.ProblemId,
                    "is_correct": int(r.IsCorrect),
                    "attempts": int(r.Attempts),
                    "score": float(r.Score) if r.Score is not None else 0.0,
                    "submit_time": r.SubmitTime.strftime("%Y-%m-%d %H:%M:%S"),
                }
                f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        exported_counts["user-problem_part.json"] = len(subs)

    conn.close()
    return ref_dir.name, event_dir.name, exported_counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Trích xuất dữ liệu từ OLTP ra thư mục raw cho DW.")
    parser.add_argument("--run-date", type=str, default=None, help="Ngày xuất event YYYY-MM-DD (mặc định: hôm nay)")
    parser.add_argument("--include-seed", action="store_true", help="Xuất cả bản ghi có UpdatedAt >= 2020-01-01 00:00:00")
    args = parser.parse_args()

    ref_b, evt_b, counts = extract_oltp_to_raw(target_date=args.run_date, include_seed=args.include_seed)
    print(f"Đã trích xuất dữ liệu OLTP ra thư mục raw/{ref_b} và raw/{evt_b}:")
    for k, v in counts.items():
        print(f" - {k}: {v} bản ghi")