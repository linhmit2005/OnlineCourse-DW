import os
import re
import time
import argparse
from pathlib import Path
from datetime import datetime, timezone

import pyodbc

# =============================================================================
# 1. CẤU HÌNH MẶC ĐỊNH 
# =============================================================================
DEFAULT_SERVER = os.getenv("SQL_SERVER", "172.17.89.76,1433")  # Thay đổi theo host:port của SQL Server
DEFAULT_DATABASE = os.getenv("SQL_DATABASE", "OnlineCourseDW")
DEFAULT_DRIVER = os.getenv("SQL_DRIVER", "ODBC Driver 17 for SQL Server")
DEFAULT_USERNAME = os.getenv("SQL_USERNAME", "<Tai khoan cua ban>")  # Thay đổi theo username của SQL Server
DEFAULT_PASSWORD = os.getenv("SQL_PASSWORD", "<Mat khau cua ban>") # Thay đổi theo password của SQL Server

DEFAULT_DATA_DIR = Path(
    os.getenv("RAW_DATA_DIR", str(Path(__file__).resolve().parent.parent / "data" / "raw"))
)

DEFAULT_START_MONTH = "2019-01"
DEFAULT_END_MONTH = "2020-12"
DEFAULT_REF_BATCH_ID = "REF_2020"

# Danh sách file Reference (tên file, is_json) khớp SourceName trong 01_bronze_to_silver.sql
REF_FILES = [
    ("course.json", True),
    ("user_profiles.jsonl", True),
    ("teacher.json", True),
    ("school.json", True),
    ("course-field.json", True),
    ("course-teacher.txt", False),
    ("course-school.txt", False),
    ("exercise-problem.txt", False),
    ("video_id-ccid.txt", False),
]

# Danh sách file Event trong từng thư mục batch_YYYY-MM
EVENT_FILES = [
    ("user.json", True),
    ("user-problem_part.json", True),
    ("user-video_part.json", True),
]


# =============================================================================
# 2. KẾT NỐI SQL SERVER & TIỆN ÍCH ĐỌC FILE
# =============================================================================
def get_connection(server: str, database: str, driver: str, username: str, password: str, trusted: bool):
    if trusted or not username:
        conn_str = (
            f"DRIVER={{{driver}}};SERVER={server};DATABASE={database};"
            "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes;"
        )
    else:
        conn_str = (
            f"DRIVER={{{driver}}};SERVER={server};DATABASE={database};"
            f"UID={username};PWD={password};"
            "Encrypt=yes;TrustServerCertificate=yes;"
        )
    conn = pyodbc.connect(conn_str, timeout=0)
    conn.timeout = 0
    return conn


def resolve_ref_file(data_dir: Path, filename: str) -> Path | None:
    """Ưu tiên tìm trong data/raw/reference/, nếu không có thì tự tìm ngoài data/raw/."""
    in_ref = data_dir / "reference" / filename
    if in_ref.is_file():
        return in_ref
    in_raw = data_dir / filename
    if in_raw.is_file():
        return in_raw
    return None


def iter_line_chunks(path: Path, chunk_size: int = 2000):
    """Đọc file theo từng cụm dòng để tiết kiệm RAM."""
    chunk = []
    line_no = 1
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s:
                continue
            chunk.append((line_no, s))
            line_no += 1
            if len(chunk) >= chunk_size:
                yield chunk
                chunk = []
    if chunk:
        yield chunk


# =============================================================================
# 3. ĐĂNG KÝ BATCH & NẠP BRONZE.SOURCERECORD
# =============================================================================
def register_batch(
    cursor,
    batch_id: str,
    batch_type: str,
    batch_month: str | None = None,
    status: str = "Succeeded",
):
    """Xóa batch cũ (nếu chạy lại) và đăng ký batch mới vào ctl.Batch."""
    cursor.execute("DELETE FROM bronze.SourceRecord WHERE BatchId = ?;", batch_id)
    cursor.execute("DELETE FROM ctl.Batch WHERE BatchId = ?;", batch_id)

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
    source_completeness = pick_check_value(
        "SourceCompleteness",
        ["Partial", "Complete", "Full"],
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


def stream_insert_file_to_bronze(
    cursor,
    batch_id: str,
    file_path: Path,
    is_json: bool = True,
    chunk_size: int = 2000,
) -> int:
    """Đọc trực tiếp từ file và nạp từng chunk vào bronze.SourceRecord."""
    source_name = file_path.name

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

    cols, col_kinds, input_sizes = [], [], []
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
    for chunk in iter_line_chunks(file_path, chunk_size=chunk_size):
        rows = []
        for idx, payload in chunk:
            row = []
            for kind, val in col_kinds:
                if kind == "const":
                    row.append(val)
                elif kind == "payload":
                    row.append(payload)
                elif kind == "lineno":
                    row.append(idx)
            rows.append(tuple(row))

        cursor.executemany(sql, rows)
        cursor.connection.commit()
        total += len(rows)

    cursor.setinputsizes([])
    print(f"    + [{batch_id}] {source_name}: đã nạp {total:,} dòng")
    return total


# =============================================================================
# 4. NẠP REFERENCE VÀ CÁC BATCH THÁNG (2019-01 -> 2020-12)
# =============================================================================
def load_reference_folder(cursor, data_dir: Path, ref_batch_id: str) -> str:
    print(f"\n[1/2] Nạp Reference từ {data_dir} -> Batch '{ref_batch_id}'...")
    missing = [fn for fn, _ in REF_FILES if resolve_ref_file(data_dir, fn) is None]
    if missing:
        raise FileNotFoundError(
            f"Thiếu file Reference trong {data_dir} (hoặc {data_dir / 'reference'}): {missing}. "
            "Hãy chạy create_monthly_batches.py trước."
        )

    register_batch(cursor, ref_batch_id, "Reference", None, "Succeeded")
    for filename, is_json in REF_FILES:
        file_path = resolve_ref_file(data_dir, filename)
        stream_insert_file_to_bronze(cursor, ref_batch_id, file_path, is_json=is_json)

    return ref_batch_id


def load_monthly_event_folders(
    cursor,
    data_dir: Path,
    start_month: str,
    end_month: str,
) -> list[str]:
    print(f"\n[2/2] Nạp các batch Event từ {start_month} đến {end_month} trong {data_dir}...")
    batch_pattern = re.compile(r"^batch_(\d{4}-\d{2})$")

    selected_dirs = []
    for entry in sorted(data_dir.iterdir()):
        if not entry.is_dir():
            continue
        m = batch_pattern.match(entry.name)
        if not m:
            continue
        ym = m.group(1)
        if start_month <= ym <= end_month:
            selected_dirs.append((ym, entry))

    if not selected_dirs:
        raise FileNotFoundError(
            f"Không tìm thấy thư mục batch_YYYY-MM nào trong khoảng {start_month} -> {end_month} "
            f"tại {data_dir}. Hãy chạy create_monthly_batches.py trước."
        )

    loaded_batches = []
    for ym, batch_dir in selected_dirs:
        batch_id = f"batch_{ym}"
        batch_month = f"{ym}-01"
        print(f"\n  -> Đang nạp {batch_id}...")
        register_batch(cursor, batch_id, "Event", batch_month, "Succeeded")

        for filename, is_json in EVENT_FILES:
            file_path = batch_dir / filename
            if not file_path.is_file():
                continue
            stream_insert_file_to_bronze(cursor, batch_id, file_path, is_json=is_json)

        loaded_batches.append(batch_id)

    return loaded_batches


def main():
    parser = argparse.ArgumentParser(
        description="Nạp dữ liệu raw (Reference + các batch tháng 2019-01 -> 2020-12) vào tầng Bronze."
    )
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Thư mục chứa dữ liệu raw")
    parser.add_argument("--start-month", type=str, default=DEFAULT_START_MONTH, help="Tháng bắt đầu (YYYY-MM)")
    parser.add_argument("--end-month", type=str, default=DEFAULT_END_MONTH, help="Tháng kết thúc (YYYY-MM)")
    parser.add_argument("--ref-batch-id", type=str, default=DEFAULT_REF_BATCH_ID, help="BatchId của Reference")
    parser.add_argument("--skip-ref", action="store_true", help="Bỏ qua nạp Reference")
    parser.add_argument("--server", type=str, default=DEFAULT_SERVER, help="SQL Server host,port")
    parser.add_argument("--database", type=str, default=DEFAULT_DATABASE, help="Tên database DW")
    parser.add_argument("--driver", type=str, default=DEFAULT_DRIVER, help="ODBC Driver")
    parser.add_argument("--username", type=str, default=DEFAULT_USERNAME, help="SQL Username")
    parser.add_argument("--password", type=str, default=DEFAULT_PASSWORD, help="SQL Password")
    parser.add_argument("--trusted", action="store_true", help="Dùng Windows Authentication")
    args = parser.parse_args()

    data_dir = args.data_dir.resolve()
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Thư mục dữ liệu không tồn tại: {data_dir}")

    t0 = time.time()
    conn = get_connection(
        server=args.server,
        database=args.database,
        driver=args.driver,
        username=args.username,
        password=args.password,
        trusted=args.trusted,
    )
    cursor = conn.cursor()

    try:
        if not args.skip_ref:
            load_reference_folder(cursor, data_dir, args.ref_batch_id)

        loaded_events = load_monthly_event_folders(
            cursor, data_dir, args.start_month, args.end_month
        )

        print("\n==========================================")
        print(f"HOÀN TẤT NẠP BRONZE ({len(loaded_events)} batch tháng) TRONG {time.time() - t0:.1f}s!")
        cursor.execute("""
            SELECT BatchId, COUNT_BIG(*) AS TotalRows
            FROM bronze.SourceRecord
            GROUP BY BatchId
            ORDER BY BatchId;
        """)
        for bid, cnt in cursor.fetchall():
            print(f"  - {bid:<15}: {cnt:,} dòng")
    finally:
        conn.close()


if __name__ == "__main__":
    main()