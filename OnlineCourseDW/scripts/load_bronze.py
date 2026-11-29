import os
import re
import json
import argparse
from pathlib import Path
from datetime import datetime, timezone

import pyodbc

# =============================================================================
# 1. CẤU HÌNH KẾT NỐI SQL SERVER & ĐƯỜNG DẪN
# =============================================================================
SERVER = os.getenv("SQL_SERVER", "172.17.89.76,1433")  # Thay đổi theo host:port của SQL Server
SERVER = os.getenv("SQL_SERVER", "host.docker.internal,1433")
DATABASE = os.getenv("SQL_DATABASE", "OnlineCourseDW")
DRIVER = "ODBC Driver 18 for SQL Server" if "ODBC Driver 18 for SQL Server" in pyodbc.drivers() else "ODBC Driver 17 for SQL Server"
SQL_USERNAME = os.getenv("SQL_USERNAME", "<Tai khoan cua ban>")  # Thay đổi theo username của SQL Server
SQL_PASSWORD = os.getenv("SQL_PASSWORD", "<Mat khau cua ban>")  # Thay đổi theo password của SQL Server

DEFAULT_DAILY_DIR = Path(os.getenv("DAILY_DATA_DIR", r"D:\Môn Kho dữ liệu\BTL - OnlineCourse\OnlineCourseDW\data\raw"))
DEFAULT_FULL_DIR = Path(os.getenv("RAW_DATA_DIR", r"D:\Môn Kho dữ liệu\BTL - OnlineCourse\OnlineCourseDW\data"))

# Tên SourceName chuẩn khớp với silver.usp_Transform_Bronze_To_Silver
SOURCE_SPECS = [
    # Reference (nếu ngày đó có hồ sơ/khóa học mới/cập nhật)
    {"name": "course.json",          "kind": "ref",   "is_json": True},
    {"name": "user_profiles.jsonl",  "kind": "ref",   "is_json": True},
    {"name": "teacher.json",         "kind": "ref",   "is_json": True},
    {"name": "school.json",          "kind": "ref",   "is_json": True},
    {"name": "course-field.json",    "kind": "ref",   "is_json": True},
    {"name": "course-teacher.txt",   "kind": "ref",   "is_json": False},
    {"name": "course-school.txt",    "kind": "ref",   "is_json": False},
    {"name": "exercise-problem.txt", "kind": "ref",   "is_json": False},
    {"name": "video_id-ccid.txt",    "kind": "ref",   "is_json": False},
    # Event (phát sinh theo ngày)
    {"name": "user.json",              "kind": "event", "is_json": True},
    {"name": "user-problem_part.json", "kind": "event", "is_json": True},
    {"name": "user-video_part.json",   "kind": "event", "is_json": True},
]


# =============================================================================
# 2. KẾT NỐI & TIỆN ÍCH THỜI GIAN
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


def validate_run_date(date_str: str) -> str:
    m = re.search(r"(\d{4}-\d{2}-\d{2})", str(date_str or ""))
    if not m:
        raise ValueError(f"--run-date phải chứa định dạng YYYY-MM-DD, nhận được: '{date_str}'")
    dt = datetime.strptime(m.group(1), "%Y-%m-%d")
    return dt.strftime("%Y-%m-%d")


def epoch_to_date_str(ts) -> str | None:
    try:
        val = float(ts)
        if 1420070400 <= val <= 1893456000:
            return datetime.fromtimestamp(val, tz=timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        pass
    return None


def iter_lines(path: Path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if s:
                yield s


def find_source_file(base_dir: Path, source_name: str) -> Path | None:
    direct = base_dir / source_name
    if direct.exists() and direct.is_file():
        return direct
    stem_jsonl = base_dir / (Path(source_name).stem + ".jsonl")
    if stem_jsonl.exists() and stem_jsonl.is_file():
        return stem_jsonl
    return None


# =============================================================================
# 3. QUẢN LÝ CTL.BATCH & GHI BRONZE.SOURCERECORD
# =============================================================================
def upsert_ctl_batch(
    cursor,
    batch_id: str,
    batch_type: str,
    run_date: str,
    status: str,
    error_message: str | None = None,
):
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
          AND c.is_computed = 0
        ORDER BY c.column_id;
    """)
    col_meta = cursor.fetchall()

    cursor.execute("""
        SELECT definition
        FROM sys.check_constraints
        WHERE parent_object_id = OBJECT_ID(N'ctl.Batch');
    """)
    check_defs = [row[0] for row in cursor.fetchall()]

    def pick_check_value(col_name: str, preferred: list[str], fallback: str) -> str:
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

    now_utc = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    batch_month_date = datetime.strptime(f"{run_date[:7]}-01", "%Y-%m-%d").date()
    run_date_obj = datetime.strptime(run_date, "%Y-%m-%d").date()
    completeness = pick_check_value(
        "SourceCompleteness",
        ["Incremental", "Daily", "Partial", "Complete", "Full"],
        "Incremental",
    )

    candidate_values = {
        "batchid": batch_id,
        "batchtype": batch_type,
        "batchmonth": batch_month_date,
        "rundate": run_date_obj,
        "batchdate": run_date_obj,
        "status": status,
        "sourcecompleteness": completeness,
        "startedatutc": now_utc,
        "finishedatutc": None if status == "Running" else now_utc,
        "endedatutc": None if status == "Running" else now_utc,
        "completedatutc": None if status == "Running" else now_utc,
        "errormessage": error_message[:2000] if error_message else None,
        "createdatutc": now_utc,
        "updatedatutc": now_utc,
    }

    cursor.execute("SELECT COUNT(*) FROM ctl.Batch WHERE BatchId = ?;", batch_id)
    exists = cursor.fetchone()[0] > 0

    if not exists:
        cols, vals = [], []
        for col_name, type_name, is_nullable, default_obj_id in col_meta:
            key = col_name.lower()
            t_low = type_name.lower()
            if key in candidate_values:
                val = candidate_values[key]
                if val is None and not is_nullable and default_obj_id == 0:
                    val = now_utc if "date" in t_low or "time" in t_low else ""
                cols.append(col_name)
                vals.append(val)
            elif not is_nullable and default_obj_id == 0:
                cols.append(col_name)
                if any(x in t_low for x in ("char", "text", "xml")):
                    vals.append(pick_check_value(col_name, [], "N/A"))
                elif any(x in t_low for x in ("date", "time")):
                    vals.append(now_utc)
                else:
                    vals.append(0)

        col_sql = ", ".join(f"[{c}]" for c in cols)
        placeholders = ", ".join(["?"] * len(vals))
        cursor.execute(f"INSERT INTO ctl.Batch ({col_sql}) VALUES ({placeholders});", vals)
    else:
        updatable_keys = [
            "status", "finishedatutc", "endedatutc", "completedatutc", "errormessage", "updatedatutc"
        ]
        set_clauses, vals = [], []
        for col_name, type_name, is_nullable, default_obj_id in col_meta:
            key = col_name.lower()
            if key in updatable_keys:
                val = candidate_values[key]
                if val is None and not is_nullable and default_obj_id == 0:
                    continue
                set_clauses.append(f"[{col_name}] = ?")
                vals.append(val)
        if set_clauses:
            vals.append(batch_id)
            cursor.execute(f"UPDATE ctl.Batch SET {', '.join(set_clauses)} WHERE BatchId = ?;", vals)

    cursor.connection.commit()


def clear_existing_bronze_batch(cursor, batch_id: str):
    cursor.execute("DELETE FROM bronze.SourceRecord WHERE BatchId = ?;", batch_id)
    cursor.connection.commit()


def bulk_insert_bronze(
    cursor,
    batch_id: str,
    source_name: str,
    source_file_label: str,
    payloads: list[str],
    is_json: bool = True,
    chunk_size: int = 2000,
) -> int:
    if not payloads:
        return 0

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

    def pick_check_value(col_name: str, preferred: list[str], fallback: str) -> str:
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
        elif key == "sourcename":
            cols.append(col_name)
            col_kinds.append(("const", source_name))
            input_sizes.append((pyodbc.SQL_WVARCHAR, 260, 0))
        elif key in ("sourcefile", "filename"):
            cols.append(col_name)
            col_kinds.append(("const", source_file_label))
            input_sizes.append((pyodbc.SQL_WVARCHAR, 512, 0))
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
    print(f"  + [{batch_id}] {source_name} ({source_file_label}): +{total:,} dòng")
    return total


# =============================================================================
# 4. THU THẬP DỮ LIỆU PHÁT SINH THEO NGÀY (RUN_DATE)
# =============================================================================
def collect_from_daily_folder(daily_dir: Path, run_date: str, folder_name: str | None = None):
    """Đọc file phát sinh của ngày từ thư mục <daily_dir>/<folder_name hoặc run_date>/."""
    sub_name = folder_name or run_date
    day_dir = daily_dir / sub_name
    items = []
    if not day_dir.exists():
        print(f" -> Không tìm thấy thư mục ngày {day_dir} (nếu không có file mới, batch vẫn ghi nhận 0 dòng).")
        return items

    for spec in SOURCE_SPECS:
        fpath = find_source_file(day_dir, spec["name"])
        if fpath is not None:
            payloads = list(iter_lines(fpath))
            items.append((spec["name"], f"{sub_name}/{fpath.name}", payloads, spec["is_json"]))
    return items


def collect_from_full_source_for_date(full_dir: Path, run_date: str):
    """Trích xuất các sự kiện Event đúng ngày YYYY-MM-DD từ tập file nguồn."""
    items = []

    enroll_path = find_source_file(full_dir, "user.json")
    if enroll_path:
        enroll_rows = []
        for line in iter_lines(enroll_path):
            try:
                obj = json.loads(line)
            except Exception:
                continue
            c_list = obj.get("course_order") or []
            t_list = obj.get("enroll_time") or []
            sub_c, sub_t = [], []
            for raw_c, raw_t in zip(c_list, t_list):
                if str(raw_t or "")[:10] == run_date:
                    sub_c.append(raw_c)
                    sub_t.append(raw_t)
            if sub_c:
                enroll_rows.append(json.dumps({
                    "id": obj.get("id"),
                    "course_order": sub_c,
                    "enroll_time": sub_t,
                }, ensure_ascii=False))
        if enroll_rows:
            items.append(("user.json", f"{enroll_path.name}@{run_date}", enroll_rows, True))

    prob_path = find_source_file(full_dir, "user-problem_part.json")
    if prob_path:
        prob_rows = []
        for line in iter_lines(prob_path):
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if str(obj.get("submit_time") or "")[:10] == run_date:
                prob_rows.append(line)
        if prob_rows:
            items.append(("user-problem_part.json", f"{prob_path.name}@{run_date}", prob_rows, True))

    video_path = find_source_file(full_dir, "user-video_part.json")
    if video_path:
        video_rows = []
        for line in iter_lines(video_path):
            try:
                obj = json.loads(line)
            except Exception:
                continue
            matched_seq = []
            for seq in obj.get("seq") or []:
                matched_segs = [
                    seg for seg in (seq.get("segment") or [])
                    if epoch_to_date_str(seg.get("local_start_time")) == run_date
                ]
                if matched_segs:
                    matched_seq.append({
                        "video_id": seq.get("video_id"),
                        "segment": matched_segs,
                    })
            if matched_seq:
                video_rows.append(json.dumps({
                    "user_id": obj.get("user_id"),
                    "seq": matched_seq,
                }, ensure_ascii=False))
        if video_rows:
            items.append(("user-video_part.json", f"{video_path.name}@{run_date}", video_rows, True))

    return items


# =============================================================================
# 5. HÀM CHÍNH
# =============================================================================
def main():
    parser = argparse.ArgumentParser(description="Nạp dữ liệu phát sinh theo ngày vào Bronze.")
    parser.add_argument("--run-date", type=str, required=True, help="Ngày dữ liệu cần nạp hoặc tên batch chứa ngày YYYY-MM-DD")
    parser.add_argument("--batch-id", type=str, default=None, help="Tùy chọn tên BatchId (mặc định: batch_<run_date>)")
    parser.add_argument("--batch-type", choices=["Event", "Reference"], default="Event", help="Loại batch trong ctl.Batch")
    parser.add_argument("--daily-dir", type=str, default=str(DEFAULT_DAILY_DIR), help="Thư mục gốc chứa thư mục ngày/batch")
    parser.add_argument("--folder-name", type=str, default=None, help="Tên thư mục con trong --daily-dir (vd: REF_2026-11-22)")
    parser.add_argument("--from-full-source", action="store_true", help="Trích xuất sự kiện đúng ngày --run-date từ thư mục dữ liệu gốc")
    parser.add_argument("--full-dir", type=str, default=str(DEFAULT_FULL_DIR), help="Thư mục dữ liệu gốc khi dùng --from-full-source")
    args = parser.parse_args()

    run_date = validate_run_date(args.run_date)
    batch_id = args.batch_id or f"batch_{run_date}"

    print(f"=== [LOAD BRONZE] BatchId={batch_id} | RunDate={run_date} | Type={args.batch_type} ===")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        upsert_ctl_batch(cursor, batch_id, args.batch_type, run_date, status="Running")
        clear_existing_bronze_batch(cursor, batch_id)

        if args.from_full_source:
            items = collect_from_full_source_for_date(Path(args.full_dir), run_date)
        else:
            folder = args.folder_name or (
                args.run_date if re.match(r"^(REF_|batch_)\d{4}-\d{2}-\d{2}$", args.run_date) else run_date
            )
            items = collect_from_daily_folder(Path(args.daily_dir), run_date, folder_name=folder)

        total_inserted = 0
        for source_name, file_label, payloads, is_json in items:
            total_inserted += bulk_insert_bronze(
                cursor=cursor,
                batch_id=batch_id,
                source_name=source_name,
                source_file_label=file_label,
                payloads=payloads,
                is_json=is_json,
            )

        upsert_ctl_batch(cursor, batch_id, args.batch_type, run_date, status="Succeeded")
        print(f"=== HOÀN TẤT [{batch_id}]: tổng {total_inserted:,} dòng đã vào bronze.SourceRecord ===")
    except Exception as exc:
        try:
            conn.rollback()
            upsert_ctl_batch(cursor, batch_id, args.batch_type, run_date, status="Failed", error_message=str(exc))
        except Exception:
            pass
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()