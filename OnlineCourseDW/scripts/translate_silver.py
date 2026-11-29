import os
import json
import time
import re
import unicodedata
import argparse
import pyodbc
from pathlib import Path
from pypinyin import lazy_pinyin
from deep_translator import GoogleTranslator

# ============================================================
# 1. CẤU HÌNH KẾT NỐI SQL SERVER & CACHE
# ============================================================
SERVER = os.getenv("SQL_SERVER", "172.17.89.76,1433")  # Thay đổi theo host:port của SQL Server
DATABASE = os.getenv("SQL_DATABASE", "OnlineCourseDW")
DRIVER = os.getenv("SQL_DRIVER", "ODBC Driver 17 for SQL Server")
SQL_USERNAME = os.getenv("SQL_USERNAME", "<Tai khoan cua ban>")  # Thay đổi theo username của SQL Server
SQL_PASSWORD = os.getenv("SQL_PASSWORD", "<Mat khau cua ban>")  # Thay đổi theo password của SQL Server

CACHE_FILE = Path(__file__).resolve().parent / "translation_cache.json"
CJK_REGEX = re.compile(r'[\u4e00-\u9fff]')

def normalize_zh(text: str) -> str:
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", str(text))
    return re.sub(r"\s+", " ", t).strip()

def has_chinese(text: str) -> bool:
    return bool(text and CJK_REGEX.search(str(text)))

def get_connection():
    conn_str = (
        f"DRIVER={{{DRIVER}}};SERVER={SERVER};DATABASE={DATABASE};"
        f"UID={SQL_USERNAME};PWD={SQL_PASSWORD};"
        "Encrypt=yes;TrustServerCertificate=yes;"
    )
    conn = pyodbc.connect(conn_str, timeout=0)
    conn.timeout = 0
    return conn

def load_cache() -> dict:
    if CACHE_FILE.exists():
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                return {normalize_zh(k): v for k, v in saved.items()}
        except Exception:
            return {}
    return {}

def save_cache(cache: dict):
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)

# ============================================================
# 2. ĐẢM BẢO CÁC CỘT TIẾNG ANH TỒN TẠI TRONG TẦNG SILVER
# ============================================================
def ensure_english_columns(cursor):
    ddl_statements = [
        """
        IF COL_LENGTH('silver.Course', 'NameEnglish') IS NULL
            ALTER TABLE silver.Course ADD NameEnglish NVARCHAR(512) NULL;
        """,
        """
        IF COL_LENGTH('silver.CourseField', 'NameEnglish') IS NULL
            ALTER TABLE silver.CourseField ADD NameEnglish NVARCHAR(256) NULL;
        """,
        """
        IF COL_LENGTH('silver.UserProfile', 'NameEnglish') IS NULL
            ALTER TABLE silver.UserProfile ADD NameEnglish NVARCHAR(256) NULL;
        """,
        """
        IF COL_LENGTH('silver.UserProfile', 'SchoolNameEnglish') IS NULL
            ALTER TABLE silver.UserProfile ADD SchoolNameEnglish NVARCHAR(512) NULL;
        """
    ]
    for stmt in ddl_statements:
        cursor.execute(stmt)
    cursor.connection.commit()

# ============================================================
# 3. CHUYỂN TỰ PINYIN SIÊU TỐC DÙNG #TEMPNAMEMAP & UPDATE JOIN
# ============================================================
def chinese_name_to_english(name: str) -> str:
    clean = normalize_zh(name)
    if not clean:
        return ""
    if not has_chinese(clean):
        return clean

    if len(clean) in (2, 3, 4) and all('\u4e00' <= ch <= '\u9fff' for ch in clean):
        syllables = lazy_pinyin(clean)
        surname = syllables[0].capitalize()
        given_name = "".join(syllables[1:]).capitalize()
        return f"{surname} {given_name}".strip()

    syllables = [s.capitalize() for s in lazy_pinyin(clean)]
    return " ".join(syllables)

def romanize_person_names_sql(cursor, table_name: str, src_col: str, tgt_col: str, max_len: int, batch_id: str = None):
    print("\n==========================================")
    print(f"Đang phiên âm Offline (Pinyin): {table_name} ({src_col} -> {tgt_col})")

    where_batch = "AND BatchId = ?" if batch_id else ""
    batch_params = (batch_id,) if batch_id else ()
    has_src = f"{src_col} IS NOT NULL AND LTRIM(RTRIM({src_col})) <> N''"
    need_eng = f"({tgt_col} IS NULL OR LTRIM(RTRIM({tgt_col})) = N'')"

    # 1) Tên không có chữ Hán: copy thẳng (so sánh theo mã ký tự BIN2 để khoảng [一-龥] luôn đúng)
    cursor.execute(f"""
        UPDATE {table_name}
        SET {tgt_col} = LEFT(LTRIM(RTRIM({src_col})), {max_len})
        WHERE {has_src} AND {need_eng}
          AND {src_col} COLLATE Latin1_General_BIN2 NOT LIKE N'%[一-龥]%'
          {where_batch};
    """, *batch_params)
    cursor.connection.commit()

    # 2) Khoảng SourceRecordId còn thiếu tên tiếng Anh
    cursor.execute(f"""
        SELECT MIN(SourceRecordId), MAX(SourceRecordId)
        FROM {table_name} WITH (NOLOCK)
        WHERE {has_src} AND {need_eng} {where_batch};
    """, *batch_params)
    min_id, max_id = cursor.fetchone()

    if min_id is None:
        print(" -> Không còn tên nào cần phiên âm.")
        return

    print(f" -> Cần phiên âm các dòng có SourceRecordId từ {min_id:,} đến {max_id:,}.")

    # 3) Đọc từng lô -> phiên âm trên RAM -> UPDATE theo khóa SourceRecordId
    #    (không dùng bảng tạm, không join theo chữ Hán)
    cursor.fast_executemany = True
    ID_STEP = 200_000
    UPDATE_STEP = 20_000
    memo = {}
    total_updated = 0
    curr_id = min_id

    while curr_id <= max_id:
        next_id = curr_id + ID_STEP - 1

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

        for i in range(0, len(updates), UPDATE_STEP):
            cursor.executemany(
                f"UPDATE {table_name} SET {tgt_col} = ? WHERE SourceRecordId = ?;",
                updates[i:i + UPDATE_STEP]
            )
            cursor.connection.commit()

        total_updated += len(updates)
        print(f"    + SourceRecordId {curr_id:,} -> {min(next_id, max_id):,}: "
              f"đọc {len(rows):,} dòng, cập nhật {len(updates):,} dòng (tổng {total_updated:,})")
        curr_id = next_id + 1

    cursor.execute(f"""
        SELECT COUNT_BIG(*) FROM {table_name} WITH (NOLOCK)
        WHERE {has_src} AND {need_eng} {where_batch};
    """, *batch_params)
    remaining = cursor.fetchone()[0]
    print(f" -> Xong {table_name}.{tgt_col}: còn {remaining:,} dòng chưa có tên tiếng Anh.")
    print(f"Đang phiên âm Offline (Pinyin): {table_name} ({src_col} -> {tgt_col})")

    where_batch = "AND BatchId = ?" if batch_id else ""
    params = (batch_id,) if batch_id else ()

    sql_copy_ascii = f"""
        UPDATE {table_name}
        SET {tgt_col} = LEFT(LTRIM(RTRIM({src_col})), {max_len})
        WHERE {src_col} IS NOT NULL
          AND LTRIM(RTRIM({src_col})) <> N''
          AND ({tgt_col} IS NULL OR LTRIM(RTRIM({tgt_col})) = N'')
          AND {src_col} NOT LIKE N'%[一-龥]%'
          {where_batch};
    """
    cursor.execute(sql_copy_ascii, params)
    cursor.connection.commit()

    print(" -> Đang lấy danh sách tên tiếng Trung duy nhất từ SQL Server...")
    query = f"""
        SELECT DISTINCT {src_col}
        FROM {table_name} WITH (NOLOCK)
        WHERE {src_col} IS NOT NULL
          AND LTRIM(RTRIM({src_col})) <> N''
          AND ({tgt_col} IS NULL OR LTRIM(RTRIM({tgt_col})) = N'')
          {where_batch};
    """
    cursor.execute(query, params)
    distinct_names = [row[0] for row in cursor.fetchall() if row[0] is not None]

    total = len(distinct_names)
    if total == 0:
        print(" -> Không còn tên tiếng Trung nào cần phiên âm.")
        return

    print(f" -> Tìm thấy {total:,} tên tiếng Trung duy nhất. Đang khởi tạo bảng tạm #TempNameMap...")

    cursor.execute(f"""
        IF OBJECT_ID('tempdb..#TempNameMap') IS NOT NULL DROP TABLE #TempNameMap;
        CREATE TABLE #TempNameMap (
            OrigName NVARCHAR({max_len}) COLLATE DATABASE_DEFAULT NOT NULL,
            EngName  NVARCHAR({max_len}) COLLATE DATABASE_DEFAULT NOT NULL
        );
    """)
    cursor.connection.commit()

    cursor.fast_executemany = True
    STEP = 50000

    for i in range(0, total, STEP):
        sub = distinct_names[i : i + STEP]
        insert_rows = []
        for orig in sub:
            orig_cut = orig[:max_len]
            eng_name = chinese_name_to_english(orig)[:max_len]
            if eng_name:
                insert_rows.append((orig_cut, eng_name))

        if insert_rows:
            cursor.executemany("INSERT INTO #TempNameMap (OrigName, EngName) VALUES (?, ?);", insert_rows)
            cursor.connection.commit()

        print(f" -> Đã phiên âm trên RAM & đẩy vào #TempNameMap: {min(i + STEP, total):,}/{total:,} tên.")

    print(" -> Đang tạo Index trên bảng tạm #TempNameMap...")
    cursor.execute("CREATE CLUSTERED INDEX IX_TempNameMap_Orig ON #TempNameMap (OrigName);")
    cursor.connection.commit()

    cursor.execute(f"""
        SELECT MIN(SourceRecordId), MAX(SourceRecordId)
        FROM {table_name} WITH (NOLOCK)
        WHERE {tgt_col} IS NULL OR LTRIM(RTRIM({tgt_col})) = N'';
    """)
    min_id, max_id = cursor.fetchone()

    if min_id is not None and max_id is not None:
        CHUNK_ID = 500000
        curr_id = min_id
        total_updated = 0
        print(f" -> Bắt đầu UPDATE JOIN theo từng lô (SourceRecordId từ {min_id:,} đến {max_id:,})...")

        while curr_id <= max_id:
            next_id = curr_id + CHUNK_ID - 1
            if batch_id:
                cursor.execute(f"""
                    UPDATE t
                    SET t.{tgt_col} = m.EngName
                    FROM {table_name} t
                    INNER JOIN #TempNameMap m ON LTRIM(RTRIM(t.{src_col})) = LTRIM(RTRIM(m.OrigName))
                    WHERE t.SourceRecordId BETWEEN ? AND ?
                      AND t.BatchId = ?
                      AND (t.{tgt_col} IS NULL OR LTRIM(RTRIM(t.{tgt_col})) = N'');
                """, (curr_id, next_id, batch_id))
            else:
                cursor.execute(f"""
                    UPDATE t
                    SET t.{tgt_col} = m.EngName
                    FROM {table_name} t
                    INNER JOIN #TempNameMap m ON LTRIM(RTRIM(t.{src_col})) = LTRIM(RTRIM(m.OrigName))
                    WHERE t.SourceRecordId BETWEEN ? AND ?
                      AND (t.{tgt_col} IS NULL OR LTRIM(RTRIM(t.{tgt_col})) = N'');
                """, (curr_id, next_id))

            affected = cursor.rowcount
            cursor.connection.commit()
            total_updated += max(0, affected)
            print(f"    + Đã quét tới ID {min(next_id, max_id):,}/{max_id:,} (Cập nhật thêm {affected:,} dòng, Tổng: {total_updated:,})")
            curr_id = next_id + 1

    cursor.execute("DROP TABLE #TempNameMap;")
    cursor.connection.commit()
    print(f" -> Hoàn tất phiên âm 100% bảng {table_name}!")

# ============================================================
# 4. ĐỒNG BỘ TÊN TRƯỜNG TỪ SILVER.SCHOOL & TỪ ĐIỂN TRƯỜNG HỌC
# ============================================================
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

def sync_school_names_in_sql(cursor):
    print("\n==========================================")
    print("Đang đồng bộ tên trường từ silver.School sang silver.UserProfile...")
    cursor.execute("""
        UPDATE u
        SET u.SchoolNameEnglish = s.NameEnglish
        FROM silver.UserProfile u
        INNER JOIN silver.School s ON u.SchoolName = s.SchoolName
        WHERE (u.SchoolNameEnglish IS NULL OR LTRIM(RTRIM(u.SchoolNameEnglish)) = N'')
          AND s.NameEnglish IS NOT NULL AND LTRIM(RTRIM(s.NameEnglish)) <> N'';
    """)
    print(f" -> Đã ánh xạ trực tiếp {cursor.rowcount:,} dòng từ silver.School.")
    cursor.connection.commit()

# ============================================================
# 5. DỊCH KHÓA HỌC & TRƯỜNG HỌC SIÊU TỐC
# ============================================================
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
    "上": "Part 1", "下": "Part 2", "一": "I", "二": "II", "三": "III"
}

def smart_offline_translate(text: str) -> str:
    res = text
    for zh, en in sorted(ACADEMIC_TERMS_DICT.items(), key=lambda x: len(x[0]), reverse=True):
        if zh in res:
            res = res.replace(zh, f" {en} ")
    if has_chinese(res):
        tokens = []
        for token in res.split():
            if has_chinese(token):
                tokens.append(" ".join([w.capitalize() for w in lazy_pinyin(token)]))
            else:
                tokens.append(token)
        res = " ".join(tokens)
    return re.sub(r"\s+", " ", res).strip()

def translate_courses_and_schools(cursor, table_name: str, src_col: str, tgt_col: str, max_len: int, cache: dict, batch_id: str = None):
    print(f"\n==========================================")
    print(f"Đang dịch ngữ nghĩa: {table_name} ({src_col} -> {tgt_col})")

    where_batch = "AND BatchId = ?" if batch_id else ""
    params = (batch_id,) if batch_id else ()

    query = f"""
        SELECT DISTINCT {src_col}
        FROM {table_name} WITH (NOLOCK)
        WHERE {src_col} IS NOT NULL
          AND LTRIM(RTRIM({src_col})) <> N''
          AND ({tgt_col} IS NULL OR LTRIM(RTRIM({tgt_col})) = N'')
          {where_batch};
    """
    cursor.execute(query, params)
    distinct_values = [row[0] for row in cursor.fetchall() if row[0] is not None]

    total = len(distinct_values)
    if total == 0:
        print(" -> Không có dữ liệu mới cần dịch.")
        return

    print(f" -> Tìm thấy {total:,} cụm từ duy nhất cần dịch.")
    google_trans = GoogleTranslator(source="zh-CN", target="en")
    cursor.fast_executemany = True

    google_fail_streak = 0
    api_circuit_open = False
    BATCH_SIZE = 30
    update_buffer = []

    for i in range(0, total, BATCH_SIZE):
        batch = distinct_values[i : i + BATCH_SIZE]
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
                numbered_lines = [f"[{idx}] {item[1]}" for idx, item in enumerate(need_api)]
                payload = "\n".join(numbered_lines)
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
                                trans_str = parsed[idx]
                                cache[orig_clean] = trans_str
                                update_buffer.append((trans_str[:max_len], orig_raw))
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

        if len(update_buffer) >= 300 or (i + BATCH_SIZE >= total):
            if update_buffer:
                if batch_id:
                    sql_up = f"""
                        UPDATE {table_name}
                        SET {tgt_col} = ?
                        WHERE {src_col} = ? AND BatchId = ?
                          AND ({tgt_col} IS NULL OR LTRIM(RTRIM({tgt_col})) = N'');
                    """
                    params_up = [(t, o, batch_id) for (t, o) in update_buffer]
                else:
                    sql_up = f"""
                        UPDATE {table_name}
                        SET {tgt_col} = ?
                        WHERE {src_col} = ?
                          AND ({tgt_col} IS NULL OR LTRIM(RTRIM({tgt_col})) = N'');
                    """
                    params_up = update_buffer

                cursor.executemany(sql_up, params_up)
                cursor.connection.commit()
                update_buffer = []

            print(f" -> Tiến độ {table_name}: {min(i + BATCH_SIZE, total):,}/{total:,} cụm từ duy nhất.")

# ============================================================
# 6. HÀM MAIN ĐIỀU PHỐI TOÀN BỘ
# ============================================================
def main():
    parser = argparse.ArgumentParser(description="Translate & Romanize Chinese columns in Silver layer.")
    parser.add_argument("--batch-id", type=str, default=None, help="Chỉ xử lý một BatchId cụ thể")
    parser.add_argument("--skip-username", action="store_true", help="Bỏ qua việc phiên âm 3.3 triệu UserName nếu muốn chạy nhanh")
    args = parser.parse_args()

    conn = get_connection()
    cursor = conn.cursor()

    print("1. Kiểm tra và bổ sung cột tiếng Anh trên tầng Silver...")
    ensure_english_columns(cursor)

    cache = load_cache()
    cache.update({normalize_zh(k): v for k, v in COMMON_SCHOOL_DICT.items()})
    save_cache(cache)

    romanize_person_names_sql(cursor, "silver.Teacher", "TeacherName", "NameEnglish", 256, args.batch_id)
    translate_courses_and_schools(cursor, "silver.Course", "CourseName", "NameEnglish", 512, cache, args.batch_id)
    sync_school_names_in_sql(cursor)
    translate_courses_and_schools(cursor, "silver.UserProfile", "SchoolName", "SchoolNameEnglish", 512, cache, args.batch_id)

    if not args.skip_username:
        romanize_person_names_sql(cursor, "silver.UserProfile", "UserName", "NameEnglish", 256, args.batch_id)

    conn.close()
    print("\nHOÀN TẤT TOÀN BỘ QUÁ TRÌNH DỊCH & PHIÊN ÂM TẦNG SILVER!")

if __name__ == "__main__":
    main()