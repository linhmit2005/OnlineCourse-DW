# Hệ thống Kho dữ liệu và Khai thác Phân tích Khóa học Trực tuyến (OnlineCourseDW)

## 1. Giới thiệu dự án
Dự án xây dựng hệ thống Kho dữ liệu (Data Warehouse) cho nền tảng khóa học trực tuyến theo kiến trúc **Medallion (Bronze – Silver – Gold)** kết hợp lược đồ chòm sao (**Fact Constellation**), quy trình **Incremental ELT** điều phối tự động bằng **Apache Airflow**, khối phân tích đa chiều **SSAS (MOLAP)** và giao diện web nghiệp vụ/trực quan hóa bằng **Streamlit**.

- **CSDL Nguồn (OLTP):** `OnlineCourseOLTP` (chuẩn hóa 3NF trên SQL Server).
- **Kho dữ liệu (DW):** `OnlineCourseDW` gồm 3 bảng Fact (`FactEnrollment`, `FactVideoSegment`, `FactProblemSubmission`), 8 bảng Dimension (`DimDate`, `DimUser`, `DimCourse`, `DimResource`, `DimProblem`, `DimTeacher`, `DimSchool`, `DimField`) và 5 bảng Bridge xử lý quan hệ N–N.
- **Cơ chế CDC & SCD:** Timestamp-based CDC dựa trên cột `UpdatedAt`; áp dụng **SCD Type 2** cho `DimUser`, `DimTeacher` và **SCD Type 1** cho `DimCourse`, `DimResource`, `DimSchool`.

## 2. Cấu trúc mã nguồn
```text
BTL - OnlineCourse/
├── dags/                                  # Các DAG Apache Airflow điều phối luồng ELT & kích hoạt SSAS
├── OnlineCourseOLTP/                      # Hệ thống giao dịch nguồn (OLTP) & Web Demo
│   ├── scripts/
│   │   └── extract.py                     # Trích xuất tăng trưởng (CDC) từ OLTP ra JSONL theo batch ngày
│   ├── sql/
│   │   └── ddl.sql                        # Khởi tạo CSDL nguồn OnlineCourseOLTP (3NF)
│   └── web_demo/
│       ├── app.py                         # Ứng dụng web nghiệp vụ OLTP (Streamlit)
│       ├── analytics_ui.py                # Giao diện báo cáo & phân tích dữ liệu (Streamlit)
│       └── video_tracker/                 # Thành phần ghi nhận sự kiện xem video (clickstream)
├── OnlineCourseDW/                        # Hệ thống Kho dữ liệu (Medallion Architecture)
│   ├── scripts/
│   │   ├── create_monthly_batches.py      # Chia tách dữ liệu lịch sử thành các lô theo tháng
│   │   ├── jsonl_utils.py                 # Tiện ích đọc/xử lý tệp JSONL
│   │   ├── load_bronze_history.py         # Nạp dữ liệu lịch sử ban đầu vào tầng Bronze
│   │   ├── load_bronze.py                 # Nạp tăng trưởng dữ liệu hàng ngày vào tầng Bronze
│   │   ├── translate_silver.py            # Dịch thuật & chuẩn hóa ngôn ngữ dữ liệu tầng Silver
│   │   └── translation_cache.json         # Bộ nhớ đệm bản dịch phục vụ translate_silver.py
│   └── sql/
│       ├── ddl/
│       │   ├── 00_control.sql             # Bảng điều khiển lô nạp (Control) & nhật ký từ chối (DQ Reject)
│       │   ├── 01_bronze.sql              # Cấu trúc bảng tầng Bronze (lưu JSON/Text thô)
│       │   ├── 02_silver.sql              # Cấu trúc bảng tầng Silver (dữ liệu đã làm sạch & làm phẳng)
│       │   ├── 03_gold.sql                # Cấu trúc lược đồ chòm sao tầng Gold (Fact, Dim, Bridge)
│       │   └── 04_reports.sql             # Các View báo cáo (rpt.*) phục vụ phân tích & trực quan hóa
│       └── procedures/
│           ├── 01_bronze_to_silver.sql    # Stored Procedure biến đổi & kiểm tra chất lượng Bronze -> Silver
│           └── 02_silver_to_gold.sql      # Stored Procedure cập nhật SCD1/SCD2 & nạp Fact Silver -> Gold
├── OnlineCourseDW_SSAS/                   # Dự án khối đa chiều SSAS (Visual Studio)
│   ├── OnlineCourseCube.slnx              # Solution Visual Studio của dự án SSAS
│   ├── OnlineCourseCube.dwproj            # Project định nghĩa khối đa chiều
│   ├── DS_OnlineCourse.ds                 # Data Source kết nối tới OnlineCourseDW
│   ├── DSV_OnlineCourse.dsv               # Data Source View lược đồ tầng Gold
│   ├── Cube_OnlineCourse.cube             # Định nghĩa khối đa chiều OLAP & các Measures
│   ├── Dim *.dim                          # 8 chiều phân tích (Course, Date, Field, Problem, Resource, School, Teacher, User)
│   └── ssas_trigger_server.py             # Server Python hỗ trợ Airflow kích hoạt Process Cube tự động
├── .gitignore                             # Danh sách tệp/thư mục loại trừ khi đẩy lên Git
└── README.md                              # Tài liệu hướng dẫn dự án