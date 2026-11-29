import os
import re
import json
import time
import random
import argparse
import unicodedata
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone

import pyodbc
from pypinyin import lazy_pinyin
from deep_translator import GoogleTranslator

# =============================================================================
# 1. CẤU HÌNH ĐƯỜNG DẪN DỮ LIỆU & KẾT NỐI SQL SERVER
# =============================================================================
SERVER = os.getenv("SQL_SERVER", "172.17.89.76,1433")
DATABASE = os.getenv("SQL_DATABASE", "OnlineCourseDW")
DRIVER = os.getenv("SQL_DRIVER", "ODBC Driver 17 for SQL Server")
SQL_USERNAME = os.getenv("SQL_USERNAME", "sa")
SQL_PASSWORD = os.getenv("SQL_PASSWORD", "Linhmit2005@")

# Đường dẫn thư mục chứa các file dữ liệu nguồn (sửa lại cho đúng máy bạn hoặc truyền qua --data-dir)
DEFAULT_DATA_DIR = Path(os.getenv("RAW_DATA_DIR", r"D:\OnlineCourseDW\data"))

# Tỷ lệ giữ lại bản ghi Reference không có tương tác (1% để demo)
INACTIVE_SAMPLE_RATE = 0.01
RANDOM_SEED = 42

# Chế độ lọc khóa học:
#   "method_b" = Khóa có đủ cả 3 chiều (Đăng ký + Video + Nộp bài) -> sạch 100% biểu đồ
#   "method_a" = Khóa có Video HOẶC Nộp bài -> giữ tối đa dữ liệu tương tác
SUBSET_MODE = "method_b"

CACHE_FILE = Path(__file__).resolve().parent / "translation_cache.json"
CJK_REGEX = re.compile(r"[\u4e00-\u9fff]")

# Tên file nguồn phải khớp chính xác với SourceName trong 01_bronze_to_silver.sql
REF_FILES = {
    "course": "course.json",
    "user_profile": "user_profiles.jsonl",
    "teacher": "teacher.json",
    "school": "school.json",
    "course_field": "course-field.json",
    "course_teacher": "course-teacher.txt",
    "course_school": "course-school.txt",
    "exercise_problem": "exercise-problem.txt",
    "video_ccid": "video_id-ccid.txt",
}

EVENT_FILES = {
    "enrollment": "user.json",
    "problem": "user-problem_part.json",
    "video": "user-video_part.json",
}


# =============================================================================
# 2. TIỆN ÍCH KẾT NỐI & ĐỌC FILE
# =============================================================================
def get_connection():
    conn_str = (
        f"DRIVER={{{DRIVER}}};SERVER={SERVER};DATABASE={DATABASE};"
        f"UID={SQL_USERNAME};PWD={SQL_PASSWORD};"
        "Encrypt=yes;TrustServerCertificate=yes;"
    )
    conn = pyodbc.connect(conn_str, timeout=0)
    conn.timeout = 0
    return conn


def find_file(data_dir: Path, filename: str) -> Path:
    """Tìm file trực tiếp hoặc trong thư mục con của data_dir."""
    direct = data_dir / filename
    if direct.exists():
        return direct
    matches = list(data_dir.rglob(filename))
    if matches:
        return matches[0]
    raise FileNotFoundError(f"Không tìm thấy file '{filename}' trong thư mục {data_dir}")


def iter_lines(path: Path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if s:
                yield s


def normalize_course_id(raw_id) -> str:
    if raw_id is None:
        return ""
    s = str(raw_id).strip()
    if not s:
        return ""
    return s if s.startswith("C_") else f"C_{s}"


def extract_month_from_str(dt_str: str, fallback: str = "2020-09") -> str:
    if not dt_str or len(dt_str) < 7:
        return fallback
    ym = dt_str[:7]
    if re.match(r"^(201[5-9]|202[0-6])-(0[1-9]|1[0-2])$", ym):
        return ym
    return fallback


def extract_month_from_epoch(ts, fallback: str = "2020-09") -> str:
    try:
        val = float(ts)
        if 1420070400 <= val <= 1893456000:  # 2015-01-01 -> 2030-01-01
            return datetime.fromtimestamp(val, tz=timezone.utc).strftime("%Y-%m")
    except Exception:
        pass
    return fallback


# =============================================================================
# 3. PHA 1: QUÉT TẬP ID ĐỒNG BỘ (METHOD B / METHOD A)
# =============================================================================
def build_subset_scope(data_dir: Path, mode: str = SUBSET_MODE):
    print("\n[PHA 1] Đang quét dữ liệu nguồn để chốt tập mẫu đồng bộ...")

    # 3.1 Ánh xạ Resource (Video & Exercise) -> Course từ course.json
    video_to_courses = defaultdict(set)
    exercise_to_courses = defaultdict(set)
    course_path = find_file(data_dir, REF_FILES["course"])
    for line in iter_lines(course_path):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        cid = normalize_course_id(obj.get("id"))
        if not cid:
            continue
        for res in obj.get("resource") or []:
            rid = str(res.get("resource_id") or "").strip()
            if rid.startswith("V_"):
                video_to_courses[rid].add(cid)
            elif rid.startswith("Ex_"):
                exercise_to_courses[rid].add(cid)

    # 3.2 Ánh xạ Problem -> Course qua exercise-problem.txt
    problem_to_courses = defaultdict(set)
    ex_prob_path = find_file(data_dir, REF_FILES["exercise_problem"])
    for line in iter_lines(ex_prob_path):
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        ex_id, pm_id = parts[0].strip(), parts[1].strip()
        if ex_id in exercise_to_courses:
            problem_to_courses[pm_id].update(exercise_to_courses[ex_id])

    # 3.3 Quét Video Event
    video_courses = set()
    video_users = set()
    video_path = find_file(data_dir, EVENT_FILES["video"])
    for line in iter_lines(video_path):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        uid = str(obj.get("user_id") or "").strip()
        if uid:
            video_users.add(uid)
        for seq in obj.get("seq") or []:
            vid = str(seq.get("video_id") or "").strip()
            if vid in video_to_courses:
                video_courses.update(video_to_courses[vid])

    # 3.4 Quét Problem Event
    problem_courses = set()
    problem_users = set()
    prob_path = find_file(data_dir, EVENT_FILES["problem"])
    for line in iter_lines(prob_path):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        uid = str(obj.get("user_id") or "").strip()
        pm_id = str(obj.get("problem_id") or "").strip()
        if uid:
            problem_users.add(uid)
        if pm_id in problem_to_courses:
            problem_courses.update(problem_to_courses[pm_id])

    # 3.5 Quét Enrollment Event (chỉ xét các khóa có đăng ký)
    enroll_courses = set()
    enroll_path = find_file(data_dir, EVENT_FILES["enrollment"])
    for line in iter_lines(enroll_path):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        for raw_c in obj.get("course_order") or []:
            cid = normalize_course_id(raw_c)
            if cid:
                enroll_courses.add(cid)

    # 3.6 Chốt tập Active Courses & Active Users
    if mode == "method_b":
        active_courses = enroll_courses & video_courses & problem_courses
    else:
        active_courses = video_courses | problem_courses

    # Chỉ giữ user thực sự có Video hoặc Problem thuộc tập active_courses
    active_users = set()
    active_videos = {v for v, cs in video_to_courses.items() if cs & active_courses}
    active_problems = {p for p, cs in problem_to_courses.items() if cs & active_courses}

    for line in iter_lines(video_path):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        uid = str(obj.get("user_id") or "").strip()
        if any(str(seq.get("video_id") or "").strip() in active_videos for seq in (obj.get("seq") or [])):
            if uid:
                active_users.add(uid)

    for line in iter_lines(prob_path):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        uid = str(obj.get("user_id") or "").strip()
        pm_id = str(obj.get("problem_id") or "").strip()
        if uid and pm_id in active_problems:
            active_users.add(uid)

    print(f" -> Chế độ lọc: {mode}")
    print(f" -> Active Courses chốt giữ 100%: {len(active_courses):,}")
    print(f" -> Active Users chốt giữ 100%:   {len(active_users):,}")

    return {
        "active_courses": active_courses,
        "active_users": active_users,
        "active_videos": active_videos,
        "active_problems": active_problems,
        "video_to_courses": video_to_courses,
        "exercise_to_courses": exercise_to_courses,
        "problem_to_courses": problem_to_courses,
    }


# =============================================================================
# 4. PHA 2: NẠP BRONZE (CTL.BATCH & BRONZE.SOURCERECORD)
# =============================================================================
def register_batch(cursor, batch_id: str, batch_type: str, batch_month: str = None, status: str = "Succeeded"):
    """Tự động khớp các cột của ctl.Batch (kể cả cột NOT NULL & CHECK constraint) rồi INSERT."""
    cursor.execute("""
        SELECT
            c.name,
            t.name AS type_name,
            c.is_nullable,
            c.default_object_id
        FROM sys.columns AS c
        INNER JOIN sys.types AS t ON t.user_type_id = c.user_type_id
        WHERE c.object_id = OBJECT_ID(N'ctl.Batch')
          AND c.is_identity = 0
          AND c.is_computed = 0;
    """)
    col_meta = cursor.fetchall()

    # Đọc CHECK constraint trên ctl.Batch (nếu có) để chọn đúng giá trị hợp lệ
    cursor.execute("""
        SELECT definition
        FROM sys.check_constraints
        WHERE parent_object_id = OBJECT_ID(N'ctl.Batch');
    """)
    check_defs = [row[0] for row in cursor.fetchall()]

    def pick_check_value(col_name: str, preferred: list, fallback: str) -> str:
        for d in check_defs:
            if col_name.lower() in d.lower():
                allowed = re.findall(r"N?'([^']+)'", d)
                if allowed:
                    for p in preferred:
                        for a in allowed:
                            if a.lower() == p.lower():
                                return a
                    return allowed[0]
        return fallback

    cursor.execute("DELETE FROM ctl.Batch WHERE BatchId = ?;", batch_id)

    now_utc = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    source_completeness = pick_check_value(
        "SourceCompleteness",
        ["Partial", "Subset", "Sample", "Complete", "Full"],
        "Partial",
    )

    candidate_values = {
        "batchid": batch_id,
        "batchtype": batch_type,
        "batchmonth": batch_month,
        "status": status,
        "sourcecompleteness": source_completeness,
        "startedatutc": now_utc,
        "finishedatutc": now_utc,
        "endedatutc": now_utc,
        "completedatutc": now_utc,
        "createdatutc": now_utc,
        "updatedatutc": now_utc,
    }

    cols, vals = [], []
    for col_name, type_name, is_nullable, default_obj_id in col_meta:
        key = col_name.lower()
        if key in candidate_values:
            cols.append(col_name)
            vals.append(candidate_values[key])
        elif not is_nullable and default_obj_id == 0:
            # Dự phòng cho mọi cột NOT NULL không có DEFAULT khác
            cols.append(col_name)
            t_low = type_name.lower()
            if any(x in t_low for x in ("char", "text", "xml")):
                vals.append(pick_check_value(col_name, [], "N/A"))
            elif any(x in t_low for x in ("date", "time")):
                vals.append(now_utc)
            else:
                vals.append(0)

    col_sql = ", ".join(f"[{c}]" for c in cols)
    placeholders = ", ".join(["?"] * len(vals))
    cursor.execute(f"INSERT INTO ctl.Batch ({col_sql}) VALUES ({placeholders});", vals)
    cursor.connection.commit()


def bulk_insert_bronze(cursor, batch_id: str, source_name: str, payloads: list, is_json: bool = True, chunk_size: int = 2000):
    if not payloads:
        return 0

    # 1. Đọc metadata cột và CHECK constraint của bronze.SourceRecord
    cursor.execute("""
        SELECT
            c.name,
            t.name AS type_name,
            c.is_nullable,
            c.default_object_id
        FROM sys.columns AS c
        INNER JOIN sys.types AS t ON t.user_type_id = c.user_type_id
        WHERE c.object_id = OBJECT_ID(N'bronze.SourceRecord')
          AND c.is_identity = 0
          AND c.is_computed = 0
        ORDER BY c.column_id;
    """)
    col_meta = cursor.fetchall()

    cursor.execute("""
        SELECT definition
        FROM sys.check_constraints
        WHERE parent_object_id = OBJECT_ID(N'bronze.SourceRecord');
    """)
    check_defs = [row[0] for row in cursor.fetchall()]

    def pick_check_value(col_name: str, preferred: list, fallback: str) -> str:
        for d in check_defs:
            if col_name.lower() in d.lower():
                allowed = re.findall(r"N?'([^']+)'", d)
                if allowed:
                    for p in preferred:
                        for a in allowed:
                            if a.lower() == p.lower():
                                return a
                    return allowed[0]
        return fallback

    payload_col_lower = "rawpayloadjson" if is_json else "rawpayloadtext"
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

    cols = []
    col_kinds = []
    input_sizes = []

    for col_name, type_name, is_nullable, default_obj_id in col_meta:
        key = col_name.lower()
        t_low = type_name.lower()

        if key == "batchid":
            cols.append(col_name)
            col_kinds.append(("const", batch_id))
            input_sizes.append((pyodbc.SQL_WVARCHAR, 64, 0))
        elif key in ("sourcename", "sourcefile", "filename"):
            cols.append(col_name)
            col_kinds.append(("const", source_name))
            input_sizes.append((pyodbc.SQL_WVARCHAR, 260, 0))
        elif key == payload_col_lower:
            cols.append(col_name)
            col_kinds.append(("payload", None))
            input_sizes.append((pyodbc.SQL_WVARCHAR, 0, 0))
        elif any(x in key for x in ("rownumber", "linenumber", "row_no", "line_no", "recordindex")):
            cols.append(col_name)
            col_kinds.append(("lineno", None))
            input_sizes.append(None)
        elif not is_nullable and default_obj_id == 0:
            cols.append(col_name)
            if any(x in t_low for x in ("date", "time")):
                col_kinds.append(("const", now_utc))
                input_sizes.append(None)
            elif any(x in t_low for x in ("char", "text", "xml", "json")):
                preferred = ["JSON", "json"] if is_json else ["TEXT", "TSV", "TXT", "text"]
                val = pick_check_value(col_name, preferred, source_name)
                col_kinds.append(("const", val))
                input_sizes.append((pyodbc.SQL_WVARCHAR, 260, 0))
            else:
                col_kinds.append(("const", 1))
                input_sizes.append(None)

    col_sql = ", ".join(f"[{c}]" for c in cols)
    placeholders = ", ".join(["?"] * len(cols))
    sql = f"INSERT INTO bronze.SourceRecord ({col_sql}) VALUES ({placeholders});"

    cursor.fast_executemany = True
    cursor.setinputsizes(input_sizes)

    total = 0
    for i in range(0, len(payloads), chunk_size):
        sub = payloads[i : i + chunk_size]
        chunk = []
        for idx, p in enumerate(sub, start=i + 1):
            row = []
            for kind, val in col_kinds:
                if kind == "const":
                    row.append(val)
                elif kind == "payload":
                    row.append(p)
                elif kind == "lineno":
                    row.append(idx)
            chunk.append(tuple(row))

        cursor.executemany(sql, chunk)
        cursor.connection.commit()
        total += len(chunk)

    cursor.setinputsizes([])
    print(f"    + [{batch_id}] {source_name}: đã nạp {total:,} dòng vào bronze.SourceRecord")
    return total


def load_reference_to_bronze(cursor, data_dir: Path, scope: dict, ref_batch_id: str = "REF_2020"):
    print(f"\n[PHA 2A] Đang lọc (100% Active + {int(INACTIVE_SAMPLE_RATE*100)}% Inactive) và nạp Reference -> Bronze...")
    rng = random.Random(RANDOM_SEED)

    active_courses = scope["active_courses"]
    active_users = scope["active_users"]

    # 1. course.json (100% Active + 1% Inactive)
    kept_courses = set()
    kept_exercises = set()
    kept_videos = set()
    course_payloads = []

    for line in iter_lines(find_file(data_dir, REF_FILES["course"])):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        cid = normalize_course_id(obj.get("id"))
        if cid in active_courses or rng.random() < INACTIVE_SAMPLE_RATE:
            course_payloads.append(line)
            if cid:
                kept_courses.add(cid)
            for res in obj.get("resource") or []:
                rid = str(res.get("resource_id") or "").strip()
                if rid.startswith("Ex_"):
                    kept_exercises.add(rid)
                elif rid.startswith("V_"):
                    kept_videos.add(rid)

    # 2. user_profiles.jsonl (100% Active + 1% Inactive; giữ nguyên bản ghi lỗi tên/emoji để Silver bắt DQ)
    user_payloads = []
    for line in iter_lines(find_file(data_dir, REF_FILES["user_profile"])):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        uid = str(obj.get("id") or "").strip()
        if uid in active_users or rng.random() < INACTIVE_SAMPLE_RATE:
            user_payloads.append(line)

    # 3. course-field.json
    cf_payloads = []
    for line in iter_lines(find_file(data_dir, REF_FILES["course_field"])):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        cid = normalize_course_id(obj.get("course_id"))
        if cid in kept_courses:
            cf_payloads.append(line)

    # 4. course-teacher.txt & teacher.json
    ct_payloads = []
    kept_teachers = set()
    for line in iter_lines(find_file(data_dir, REF_FILES["course_teacher"])):
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].strip() in kept_courses:
            ct_payloads.append(line)
            kept_teachers.add(parts[1].strip())

    teacher_payloads = []
    for line in iter_lines(find_file(data_dir, REF_FILES["teacher"])):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if str(obj.get("id") or "").strip() in kept_teachers:
            teacher_payloads.append(line)

    # 5. course-school.txt & school.json
    cs_payloads = []
    kept_schools = set()
    for line in iter_lines(find_file(data_dir, REF_FILES["course_school"])):
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].strip() in kept_courses:
            cs_payloads.append(line)
            kept_schools.add(parts[1].strip())

    school_payloads = []
    for line in iter_lines(find_file(data_dir, REF_FILES["school"])):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if str(obj.get("id") or "").strip() in kept_schools:
            school_payloads.append(line)

    # 6. exercise-problem.txt & video_id-ccid.txt
    ep_payloads = []
    for line in iter_lines(find_file(data_dir, REF_FILES["exercise_problem"])):
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].strip() in kept_exercises:
            ep_payloads.append(line)

    vc_payloads = []
    for line in iter_lines(find_file(data_dir, REF_FILES["video_ccid"])):
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].strip() in kept_videos:
            vc_payloads.append(line)

    # Đăng ký batch REF_2020 và đẩy vào Bronze
    register_batch(cursor, ref_batch_id, "Reference", None, "Succeeded")
    bulk_insert_bronze(cursor, ref_batch_id, REF_FILES["course"], course_payloads, is_json=True)
    bulk_insert_bronze(cursor, ref_batch_id, REF_FILES["user_profile"], user_payloads, is_json=True)
    bulk_insert_bronze(cursor, ref_batch_id, REF_FILES["teacher"], teacher_payloads, is_json=True)
    bulk_insert_bronze(cursor, ref_batch_id, REF_FILES["school"], school_payloads, is_json=True)
    bulk_insert_bronze(cursor, ref_batch_id, REF_FILES["course_field"], cf_payloads, is_json=True)
    bulk_insert_bronze(cursor, ref_batch_id, REF_FILES["course_teacher"], ct_payloads, is_json=False)
    bulk_insert_bronze(cursor, ref_batch_id, REF_FILES["course_school"], cs_payloads, is_json=False)
    bulk_insert_bronze(cursor, ref_batch_id, REF_FILES["exercise_problem"], ep_payloads, is_json=False)
    bulk_insert_bronze(cursor, ref_batch_id, REF_FILES["video_ccid"], vc_payloads, is_json=False)

    return ref_batch_id


def load_events_to_bronze(cursor, data_dir: Path, scope: dict):
    print("\n[PHA 2B] Đang chia Event đồng bộ theo tháng (batch_YYYY-MM) và nạp Bronze...")
    active_courses = scope["active_courses"]
    active_users = scope["active_users"]
    active_videos = scope["active_videos"]
    active_problems = scope["active_problems"]

    # Lưu payload theo tháng: buckets[ym][source_name] = [json_str, ...]
    buckets = defaultdict(lambda: defaultdict(list))

    # 1. user.json (Enrollment) -> tách mảng song song (course_order, enroll_time) theo tháng
    for line in iter_lines(find_file(data_dir, EVENT_FILES["enrollment"])):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        uid = str(obj.get("id") or "").strip()
        if uid not in active_users:
            continue

        c_list = obj.get("course_order") or []
        t_list = obj.get("enroll_time") or []
        per_month = defaultdict(lambda: ([], []))
        for raw_c, raw_t in zip(c_list, t_list):
            if normalize_course_id(raw_c) in active_courses:
                ym = extract_month_from_str(str(raw_t))
                per_month[ym][0].append(raw_c)
                per_month[ym][1].append(raw_t)

        for ym, (mc, mt) in per_month.items():
            payload = json.dumps({"id": uid, "course_order": mc, "enroll_time": mt}, ensure_ascii=False)
            buckets[ym][EVENT_FILES["enrollment"]].append(payload)

    # 2. user-problem_part.json (ProblemSubmission)
    for line in iter_lines(find_file(data_dir, EVENT_FILES["problem"])):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        uid = str(obj.get("user_id") or "").strip()
        pm_id = str(obj.get("problem_id") or "").strip()
        if uid in active_users and pm_id in active_problems:
            ym = extract_month_from_str(str(obj.get("submit_time") or ""))
            buckets[ym][EVENT_FILES["problem"]].append(line)

    # 3. user-video_part.json (VideoSegment) -> tách theo tháng của local_start_time
    for line in iter_lines(find_file(data_dir, EVENT_FILES["video"])):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        uid = str(obj.get("user_id") or "").strip()
        if uid not in active_users:
            continue

        per_month_seq = defaultdict(list)
        for seq in obj.get("seq") or []:
            vid = str(seq.get("video_id") or "").strip()
            if vid not in active_videos:
                continue
            segs_by_m = defaultdict(list)
            for seg in seq.get("segment") or []:
                ym = extract_month_from_epoch(seg.get("local_start_time"))
                segs_by_m[ym].append(seg)
            for ym, seg_list in segs_by_m.items():
                per_month_seq[ym].append({"video_id": vid, "segment": seg_list})

        for ym, seq_list in per_month_seq.items():
            payload = json.dumps({"user_id": uid, "seq": seq_list}, ensure_ascii=False)
            buckets[ym][EVENT_FILES["video"]].append(payload)

    event_batch_ids = []
    for ym in sorted(buckets.keys()):
        batch_id = f"batch_{ym}"
        batch_month = f"{ym}-01"
        register_batch(cursor, batch_id, "Event", batch_month, "Succeeded")
        for src_name, payloads in buckets[ym].items():
            bulk_insert_bronze(cursor, batch_id, src_name, payloads, is_json=True)
        event_batch_ids.append(batch_id)

    print(f" -> Đã nạp xong {len(event_batch_ids)} batch Event theo tháng vào Bronze.")
    return event_batch_ids


# =============================================================================
# 5. PHA 3: DỊCH & PHIÊN ÂM TẦNG SILVER (CHỈ CHẠY 1 LẦN CHO LỊCH SỬ)
# =============================================================================
COMMON_SCHOOL_DICT = {
    "清华大学": "Tsinghua University", "北京大学": "Peking University",
    "湖南大学": "Hunan University", "昆明理工大学": "Kunming University of Science and Technology",
    "北京农学院": "Beijing University of Agriculture", "云南民族大学": "Yunnan Minzu University",
    "浙江大学": "Zhejiang University", "复旦大学": "Fudan University",
    "上海交通大学": "Shanghai Jiao Tong University", "南京大学": "Nanjing University",
    "武汉大学": "Wuhan University", "华中科技大学": "Huazhong University of Science and Technology",
    "四川大学": "Sichuan University", "中山大学": "Sun Yat-sen University",
    "西安交通大学": "Xi'an Jiaotong University", "哈尔滨工业大学": "Harbin Institute of Technology",
    "北京航空航天大学": "Beihang University", "北京理工大学": "Beijing Institute of Technology",
    "中国人民大学": "Renmin University of China", "北京师范大学": "Beijing Normal University",
    "南开大学": "Nankai University", "天津大学": "Tianjin University",
    "山东大学": "Shandong University", "中南大学": "Central South University",
    "厦门大学": "Xiamen University", "东南大学": "Southeast University",
    "同济大学": "Tongji University", "吉林大学": "Jilin University",
    "大连理工大学": "Dalian University of Technology", "西北工业大学": "Northwestern Polytechnical University",
    "华南理工大学": "South China University of Technology", "重庆大学": "Chongqing University",
    "电子科技大学": "University of Electronic Science and Technology of China",
    "兰州大学": "Lanzhou University", "东北大学": "Northeastern University",
    "中国农业大学": "China Agricultural University", "华东师范大学": "East China Normal University",
}

ACADEMIC_TERMS_DICT = {
    "大学": "University", "学院": "College", "职业技术学院": "Vocational and Technical College",
    "理工大学": "University of Science and Technology", "师范大学": "Normal University",
    "医科大学": "Medical University", "农业大学": "Agricultural University",
    "工业大学": "University of Technology", "科技大学": "University of Science and Technology",
    "财经大学": "University of Finance and Economics", "交通大学": "Jiaotong University",
    "航空航天大学": "University of Aeronautics and Astronautics", "中医药大学": "University of Chinese Medicine",
    "外国语大学": "International Studies University", "政法大学": "University of Political Science and Law",
    "导论": "Introduction to", "概论": "Introduction to", "基础": "Fundamentals of",
    "原理": "Principles of", "教程": "Tutorial", "高级": "Advanced", "中级": "Intermediate",
    "初级": "Elementary", "入门": "Introduction", "实务": "Practice", "实验": "Experiment",
    "设计与实践": "Design and Practice", "程序设计": "Programming", "数据结构": "Data Structures",
    "算法": "Algorithms", "人工智能": "Artificial Intelligence", "机器学习": "Machine Learning",
    "深度学习": "Deep Learning", "大数据": "Big Data", "数据库": "Database",
    "操作系统": "Operating Systems", "计算机网络": "Computer Networks", "软件工程": "Software Engineering",
    "高等数学": "Advanced Mathematics", "线性代数": "Linear Algebra", "概率论": "Probability Theory",
    "微积分": "Calculus", "大学物理": "College Physics", "大学英语": "College English",
    "无机化学": "Inorganic Chemistry", "有机化学": "Organic Chemistry", "分析化学": "Analytical Chemistry",
    "物理化学": "Physical Chemistry", "生物化学": "Biochemistry", "分子生物学": "Molecular Biology",
    "微观经济学": "Microeconomics", "宏观经济学": "Macroeconomics", "管理学": "Management",
    "会计学": "Accounting", "财务管理": "Financial Management", "市场营销": "Marketing",
    "金融学": "Finance", "国际贸易": "International Trade", "民法": "Civil Law",
    "刑法": "Criminal Law", "宪法": "Constitutional Law", "心理学": "Psychology",
    "思想政治": "Ideological and Political", "教育学": "Education", "中国": "Chinese",
    "现代": "Modern", "当代": "Contemporary", "历史": "History", "文化": "Culture",
    "艺术": "Art", "音乐": "Music", "体育": "Physical Education", "医学": "Medicine",
    "临床": "Clinical", "护理": "Nursing", "中医": "Traditional Chinese Medicine",
    "英语": "English", "日语": "Japanese", "法语": "French", "德语": "German",
    "上": "Part 1", "下": "Part 2", "一": "I", "二": "II", "三": "III",
}


def normalize_zh(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text))).strip()


def has_chinese(text: str) -> bool:
    return bool(text and CJK_REGEX.search(str(text)))


def load_cache() -> dict:
    if CACHE_FILE.exists():
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                return {normalize_zh(k): v for k, v in json.load(f).items()}
        except Exception:
            return {}
    return {}


def save_cache(cache: dict):
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def ensure_english_columns(cursor):
    ddls = [
        "IF COL_LENGTH('silver.Course', 'NameEnglish') IS NULL ALTER TABLE silver.Course ADD NameEnglish NVARCHAR(512) NULL;",
        "IF COL_LENGTH('silver.CourseField', 'NameEnglish') IS NULL ALTER TABLE silver.CourseField ADD NameEnglish NVARCHAR(256) NULL;",
        "IF COL_LENGTH('silver.UserProfile', 'NameEnglish') IS NULL ALTER TABLE silver.UserProfile ADD NameEnglish NVARCHAR(256) NULL;",
        "IF COL_LENGTH('silver.UserProfile', 'SchoolNameEnglish') IS NULL ALTER TABLE silver.UserProfile ADD SchoolNameEnglish NVARCHAR(512) NULL;",
    ]
    for stmt in ddls:
        cursor.execute(stmt)
    cursor.connection.commit()


def chinese_name_to_english(name: str) -> str:
    clean = normalize_zh(name)
    if not clean:
        return ""
    if not has_chinese(clean):
        return clean
    if len(clean) in (2, 3, 4) and all("\u4e00" <= ch <= "\u9fff" for ch in clean):
        syllables = lazy_pinyin(clean)
        return f"{syllables[0].capitalize()} {''.join(syllables[1:]).capitalize()}".strip()
    return " ".join(s.capitalize() for s in lazy_pinyin(clean))


def smart_offline_translate(text: str) -> str:
    res = text
    for zh, en in sorted(ACADEMIC_TERMS_DICT.items(), key=lambda x: len(x[0]), reverse=True):
        if zh in res:
            res = res.replace(zh, f" {en} ")
    if has_chinese(res):
        tokens = [
            " ".join(w.capitalize() for w in lazy_pinyin(tok)) if has_chinese(tok) else tok
            for tok in res.split()
        ]
        res = " ".join(tokens)
    return re.sub(r"\s+", " ", res).strip()


def romanize_person_names_sql(cursor, table_name: str, src_col: str, tgt_col: str, max_len: int, batch_id: str = None):
    print(f" -> Phiên âm Pinyin: {table_name} ({src_col} -> {tgt_col})")
    where_batch = "AND BatchId = ?" if batch_id else ""
    batch_params = (batch_id,) if batch_id else ()
    has_src = f"{src_col} IS NOT NULL AND LTRIM(RTRIM({src_col})) <> N''"
    need_eng = f"({tgt_col} IS NULL OR LTRIM(RTRIM({tgt_col})) = N'')"

    cursor.execute(f"""
        UPDATE {table_name}
        SET {tgt_col} = LEFT(LTRIM(RTRIM({src_col})), {max_len})
        WHERE {has_src} AND {need_eng}
          AND {src_col} COLLATE Latin1_General_BIN2 NOT LIKE N'%[一-龥]%'
          {where_batch};
    """, *batch_params)
    cursor.connection.commit()

    cursor.execute(f"""
        SELECT MIN(SourceRecordId), MAX(SourceRecordId)
        FROM {table_name} WITH (NOLOCK)
        WHERE {has_src} AND {need_eng} {where_batch};
    """, *batch_params)
    min_id, max_id = cursor.fetchone()
    if min_id is None:
        return

    cursor.fast_executemany = True
    memo = {}
    curr_id = min_id
    while curr_id <= max_id:
        next_id = curr_id + 200_000 - 1
        cursor.execute(f"""
            SELECT SourceRecordId, {src_col}
            FROM {table_name} WITH (NOLOCK)
            WHERE SourceRecordId BETWEEN ? AND ?
              AND {has_src} AND {need_eng} {where_batch};
        """, curr_id, next_id, *batch_params)
        rows = cursor.fetchall()

        updates = []
        for record_id, name in rows:
            eng = memo.get(name)
            if eng is None:
                eng = chinese_name_to_english(name)[:max_len]
                memo[name] = eng
            if eng:
                updates.append((eng, record_id))

        for i in range(0, len(updates), 20_000):
            cursor.executemany(
                f"UPDATE {table_name} SET {tgt_col} = ? WHERE SourceRecordId = ?;",
                updates[i : i + 20_000],
            )
            cursor.connection.commit()
        curr_id = next_id + 1


def translate_text_column(cursor, table_name: str, src_col: str, tgt_col: str, max_len: int, cache: dict, batch_id: str = None):
    print(f" -> Dịch ngữ nghĩa: {table_name} ({src_col} -> {tgt_col})")
    where_batch = "AND BatchId = ?" if batch_id else ""
    params = (batch_id,) if batch_id else ()

    cursor.execute(f"""
        SELECT DISTINCT {src_col}
        FROM {table_name} WITH (NOLOCK)
        WHERE {src_col} IS NOT NULL AND LTRIM(RTRIM({src_col})) <> N''
          AND ({tgt_col} IS NULL OR LTRIM(RTRIM({tgt_col})) = N'')
          {where_batch};
    """, params)
    distinct_values = [r[0] for r in cursor.fetchall() if r[0] is not None]
    total = len(distinct_values)
    if total == 0:
        return

    google_trans = GoogleTranslator(source="zh-CN", target="en")
    cursor.fast_executemany = True
    google_fail_streak = 0
    api_circuit_open = False
    update_buffer = []

    for i in range(0, total, 30):
        batch = distinct_values[i : i + 30]
        need_api = []
        for orig in batch:
            clean = normalize_zh(orig)
            if clean in cache:
                update_buffer.append((cache[clean][:max_len], orig))
            elif not has_chinese(clean):
                cache[clean] = clean
                update_buffer.append((clean[:max_len], orig))
            else:
                need_api.append((orig, clean))

        if need_api:
            translated_ok = False
            if not api_circuit_open:
                payload = "\n".join(f"[{idx}] {item[1]}" for idx, item in enumerate(need_api))
                try:
                    time.sleep(0.5)
                    resp = google_trans.translate(payload)
                    if resp:
                        parsed = {}
                        for line in resp.split("\n"):
                            m = re.match(r"^\[(\d+)\]\s*(.+)$", line.strip())
                            if m:
                                parsed[int(m.group(1))] = m.group(2).strip()
                        if len(parsed) == len(need_api):
                            for idx, (orig_raw, orig_clean) in enumerate(need_api):
                                cache[orig_clean] = parsed[idx]
                                update_buffer.append((parsed[idx][:max_len], orig_raw))
                            translated_ok = True
                            google_fail_streak = 0
                except Exception:
                    google_fail_streak += 1
                    if google_fail_streak >= 2:
                        api_circuit_open = True

            if not translated_ok:
                for orig_raw, orig_clean in need_api:
                    trans_str = smart_offline_translate(orig_clean)
                    cache[orig_clean] = trans_str
                    update_buffer.append((trans_str[:max_len], orig_raw))
            save_cache(cache)

        if len(update_buffer) >= 300 or (i + 30 >= total):
            if update_buffer:
                if batch_id:
                    sql_up = f"UPDATE {table_name} SET {tgt_col} = ? WHERE {src_col} = ? AND BatchId = ? AND ({tgt_col} IS NULL OR LTRIM(RTRIM({tgt_col})) = N'');"
                    params_up = [(t, o, batch_id) for (t, o) in update_buffer]
                else:
                    sql_up = f"UPDATE {table_name} SET {tgt_col} = ? WHERE {src_col} = ? AND ({tgt_col} IS NULL OR LTRIM(RTRIM({tgt_col})) = N'');"
                    params_up = update_buffer
                cursor.executemany(sql_up, params_up)
                cursor.connection.commit()
                update_buffer = []


def run_translation_once(cursor, ref_batch_id: str, skip_username: bool = False):
    print(f"\n[PHA 3B] Đang dịch & phiên âm tầng Silver cho batch {ref_batch_id}...")
    ensure_english_columns(cursor)
    cache = load_cache()
    cache.update({normalize_zh(k): v for k, v in COMMON_SCHOOL_DICT.items()})
    save_cache(cache)

    romanize_person_names_sql(cursor, "silver.Teacher", "TeacherName", "NameEnglish", 256, ref_batch_id)
    translate_text_column(cursor, "silver.Course", "CourseName", "NameEnglish", 512, cache, ref_batch_id)
    translate_text_column(cursor, "silver.CourseField", "FieldName", "NameEnglish", 256, cache, ref_batch_id)
    translate_text_column(cursor, "silver.School", "SchoolName", "NameEnglish", 512, cache, ref_batch_id)

    cursor.execute("""
        UPDATE u
        SET u.SchoolNameEnglish = s.NameEnglish
        FROM silver.UserProfile u
        INNER JOIN silver.School s ON u.SchoolName = s.SchoolName
        WHERE u.BatchId = ?
          AND (u.SchoolNameEnglish IS NULL OR LTRIM(RTRIM(u.SchoolNameEnglish)) = N'')
          AND s.NameEnglish IS NOT NULL AND LTRIM(RTRIM(s.NameEnglish)) <> N'';
    """, ref_batch_id)
    cursor.connection.commit()

    translate_text_column(cursor, "silver.UserProfile", "SchoolName", "SchoolNameEnglish", 512, cache, ref_batch_id)
    if not skip_username:
        romanize_person_names_sql(cursor, "silver.UserProfile", "UserName", "NameEnglish", 256, ref_batch_id)


# =============================================================================
# 6. PHA 4: GỌI STORED PROCEDURE SILVER & GOLD
# =============================================================================
def exec_sp(cursor, sp_name: str, batch_id: str):
    t0 = time.time()
    cursor.execute(f"EXEC {sp_name} @BatchId = ?;", batch_id)
    # Đọc hết các result set (bảng @Summary) để tránh treo kết nối
    while True:
        if cursor.description:
            cursor.fetchall()
        if not cursor.nextset():
            break
    cursor.connection.commit()
    print(f"    + {sp_name} ('{batch_id}') -> OK ({time.time() - t0:.1f}s)")


def main():
    parser = argparse.ArgumentParser(description="Chạy 1 lần: Lọc lịch sử đồng bộ và nạp toàn trình Bronze -> Silver -> Translate -> Gold.")
    parser.add_argument("--data-dir", type=str, default=str(DEFAULT_DATA_DIR), help="Thư mục chứa các file dữ liệu nguồn")
    parser.add_argument("--mode", choices=["method_b", "method_a"], default=SUBSET_MODE, help="method_b (172 khóa đủ 3 chiều) hoặc method_a (912 khóa)")
    parser.add_argument("--skip-username", action="store_true", help="Bỏ qua phiên âm UserName nếu muốn chạy nhanh hơn")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    if not data_dir.exists():
        raise FileNotFoundError(f"Thư mục dữ liệu không tồn tại: {data_dir}")

    t_start = time.time()
    scope = build_subset_scope(data_dir, mode=args.mode)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        # 1. Nạp Bronze (Reference + Event theo tháng)
        ref_batch_id = load_reference_to_bronze(cursor, data_dir, scope, ref_batch_id="REF_2020")
        event_batch_ids = load_events_to_bronze(cursor, data_dir, scope)

        # 2. Chạy Silver cho REF_2020 -> Dịch 1 lần -> Chạy Gold cho REF_2020
        print("\n[PHA 3A] Đang chạy Bronze -> Silver cho Reference...")
        exec_sp(cursor, "silver.usp_Transform_Bronze_To_Silver", ref_batch_id)

        run_translation_once(cursor, ref_batch_id, skip_username=args.skip_username)

        print("\n[PHA 4A] Đang chạy Silver -> Gold cho Reference (Dim + Bridge)...")
        exec_sp(cursor, "gold.usp_Transform_Silver_To_Gold", ref_batch_id)

        # 3. Chạy Silver -> Gold cho từng batch Event theo thứ tự thời gian
        print("\n[PHA 4B] Đang chạy Silver -> Gold cho các batch Event lịch sử...")
        for bid in event_batch_ids:
            exec_sp(cursor, "silver.usp_Transform_Bronze_To_Silver", bid)
            exec_sp(cursor, "gold.usp_Transform_Silver_To_Gold", bid)

        # 4. In bảng đối chiếu kết quả cuối cùng
        print("\n==========================================")
        print("TỔNG KẾT KHO DỮ LIỆU SAU KHI NẠP LẠI LỊCH SỬ:")
        cursor.execute("""
            SELECT N'gold.DimCourse',             COUNT_BIG(*) FROM gold.DimCourse
            UNION ALL SELECT N'gold.DimUser (current)',     COUNT_BIG(*) FROM gold.DimUser WHERE IsCurrent = 1
            UNION ALL SELECT N'gold.FactEnrollment',        COUNT_BIG(*) FROM gold.FactEnrollment
            UNION ALL SELECT N'gold.FactVideoSegment',      COUNT_BIG(*) FROM gold.FactVideoSegment
            UNION ALL SELECT N'gold.FactProblemSubmission', COUNT_BIG(*) FROM gold.FactProblemSubmission
            UNION ALL SELECT N'dq.RejectRecord (Silver)',   COUNT_BIG(*) FROM dq.RejectRecord WHERE LayerName = N'Silver';
        """)
        for tbl, cnt in cursor.fetchall():
            print(f"  - {tbl:<28}: {cnt:,}")

        print(f"\nHOÀN TẤT TOÀN BỘ TRONG {time.time() - t_start:.1f}s!")
    finally:
        conn.close()


if __name__ == "__main__":
    main()