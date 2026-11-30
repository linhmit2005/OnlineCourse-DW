# Xây dựng kho dữ liệu hệ thống học trực tuyến

## 1. Giới thiệu dự án
Dự án xây dựng hệ Kho dữ liệu (Data Warehouse) cho nền tảng khóa học trực tuyến theo kiến trúc Medallion (Bronze – Silver – Gold) kết hợp lược đồ chòm sao (Fact Constellation), quy trình Incremental ELT điều phối tự động bằng Apache Airflow, khối phân tích đa chiều SSAS Cube và giao diện web nghiệp vụ/trực quan hóa bằng Streamlit.

- CSDL Nguồn (OLTP): `OnlineCourseOLTP` (chuẩn hóa 3NF trên SQL Server).
- Kho dữ liệu (DW): `OnlineCourseDW` gồm 3 bảng Fact (`FactEnrollment`, `FactVideoSegment`, `FactProblemSubmission`), 8 bảng Dimension (`DimDate`, `DimUser`, `DimCourse`, `DimResource`, `DimProblem`, `DimTeacher`, `DimSchool`, `DimField`) và 5 bảng Bridge xử lý quan hệ N–N.
- Cơ chế CDC & SCD: Timestamp-based CDC dựa trên cột `UpdatedAt`; áp dụng SCD Type 2 cho `DimUser`, `DimTeacher` và SCD Type 1 cho `DimCourse`, `DimResource`, `DimSchool`.

## 2. Cấu trúc mã nguồn
```text
BTL - OnlineCourse/
├── dags/                                  # Các DAG Apache Airflow điều phối luồng ELT & kích hoạt SSAS
├── OnlineCourseOLTP/                      # Hệ thống giao dịch nguồn (OLTP) & Web Demo
│   ├── scripts/
│   │   └── extract.py                     # Trích xuất tăng trưởng (CDC) từ OLTP ra JSONL theo batch ngày
│   ├── sql/
│   │   ├──  ddl.sql                       # Khởi tạo CSDL nguồn OnlineCourseOLTP (3NF)
│   │   └──  insert.sql                # Nạp bản ghi mẫu cho website (dữ liệu từ Datawarehouse)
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
│       ├── procedures/
│       │     ├── 01_bronze_to_silver.sql    # Stored Procedure biến đổi & kiểm tra chất lượng Bronze -> Silver
│       │     └── 02_silver_to_gold.sql      # Stored Procedure cập nhật SCD1/SCD2 & nạp Fact Silver -> Gold
│       ├── 01_run_history_bronze_to_silver.sql    # Nạp bản ghi lịch sử từ tầng Bronze -> Silver
│       ├── 02_run_history_silver_to_gold.sql      # Nạp bản ghi lịch sử từ tầng Silver -> Gold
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
  ```

## 3. Yêu cầu hệ thống & Cài đặt
- Phần mềm: Microsoft SQL Server, SSMS, SQL Server Analysis Services (SSAS Multidimensional), Visual Studio, Python 3.10+, Apache Airflow.
- Cài đặt thư viện Python:
  ```bash
  pip install pyodbc pandas streamlit plotly requests
  ```
## 4. Tải bộ dữ liệu nguồn (Dataset)
Do dung lượng bộ dữ liệu gốc vượt quá giới hạn lưu trữ của GitHub (>100 MB), toàn bộ dữ liệu thô được lưu trữ trên Google Drive:
- Link tải: [Tải Dataset OnlineCourse (Google Drive)](https://drive.google.com/file/d/1Ie9fd0KQ4SnU_xpyPU6lHBLN0vCgfY93/view?usp=sharing)
- Cách sử dụng: Tải về, giải nén và đặt toàn bộ tệp dữ liệu vào thư mục `OnlineCourseDW/data/` trước khi chạy Bước 2.

## 5. Hướng dẫn chạy hệ thống

### Bước 1: Khởi tạo CSDL OLTP và Kho dữ liệu (SSMS)
1. Chạy file `OnlineCourseOLTP/sql/ddl.sql` để tạo CSDL `OnlineCourseOLTP`.
2. Chạy lần lượt 5 file DDL trong `OnlineCourseDW/sql/ddl/` theo đúng thứ tự:
   `00_control.sql` → `01_bronze.sql` → `02_silver.sql` → `03_gold.sql` → `04_reports.sql`.
3. Chạy 2 file Stored Procedure trong `OnlineCourseDW/sql/procedures/`:
   `01_bronze_to_silver.sql` → `02_silver_to_gold.sql`.

### Bước 2: Nạp dữ liệu lịch sử (chạy 1 lần đầu theo thứ tự)
```bash
python OnlineCourseDW/scripts/create_monthly_batches.py
python OnlineCourseDW/scripts/load_bronze_history.py
OnlineCourseDW/sql/run_history_bronze_to_silver.sql
python OnlineCourseDW/scripts/translate_silver.py
OnlineCourseDW/sql/run_history_silver_to_gold.sql
```
* Chú ý: Thay đổi cấu hình kết nối SQL Server và đường dẫn tương ứng với máy. Bộ dữ liệu có dung lượng khá lớn nên quá trình nạp lịch sử sẽ mất một chút thời gian.

### Bước 3: Triển khai khối đa chiều SSAS
1. Mở `OnlineCourseDW_SSAS/OnlineCourseCube.slnx` bằng Visual Studio.
2. Kiểm tra chuỗi kết nối trong `DS_OnlineCourse.ds`, sau đó chọn **Deploy** và **Process** khối `Cube_OnlineCourse`.
3. Khởi chạy server kích hoạt xử lý Cube tự động:
   ```bash
   python OnlineCourseDW_SSAS/ssas_trigger_server.py
   ```

### Bước 4: Chạy luồng ELT tăng trưởng & Web Demo
- Chạy tự động qua Airflow: Đưa thư mục `dags/` vào môi trường Apache Airflow và kích hoạt (Unpause/Trigger) DAG để chạy khép kín: `extract.py` → `load_bronze.py` → `Bronze -> Silver` → `Silver -> Gold` → Process SSAS.
- Chạy file OnlineCourseOLTP/sql/insert.sql để lấy dữ liệu mẫu cho website (dữ liệu lấy từ OnlineCourseDW).
- Chạy ứng dụng Web nghiệp vụ & Báo cáo (Streamlit):
  ```bash
  streamlit run OnlineCourseOLTP/web_demo/app.py
  ```
- Thao tác tạo / cập nhật dữ liệu trên web
- Lên cổng Web UI của Airflow tại http://localhost:8080 và ấn Trigger DAG để xem ngay cách luồng dữ liệu hoạt động mà không phải chờ cuối ngày.

*Chú ý: Nếu không dùng Apache Airflow thì có thể xem cách dữ liệu hàng ngày được đẩy vào kho bằng cách chạy thủ công theo thứ tự:
   ```bash
   python OnlineCourseOLTP/scripts/extract.py
   python OnlineCourseDW/scripts/load_bronze.py 
   EXEC silver.usp_Transform_Bronze_To_Silver @BatchId = N'<BATCH_ID_VUA_NAP>';
   EXEC gold.usp_Transform_Silver_To_Gold @BatchId = N'<BATCH_ID_VUA_NAP>';
   ```

## 6. Danh sách thành viên & Phân công nhiệm vụ
| STT | Họ và tên | Mã sinh viên | Nhiệm vụ chính |
| :---: | :--- | :---: | :--- |
| 1 | Vũ Thu Huyền | B23DCKD031 | Xây dựng luồng trích xuất dữ liệu lịch và dữ liệu tăng trưởng (CDC/OLTP, clickstream). Thiết kế, làm sạch và chuẩn hóa dữ liệu từ tầng Bronze sang tầng Silver trên SQL Server. Kiểm tra chất lượng dữ liệu đầu vào trước khi nạp kho. Tham gia viết báo cáo.|
| 2 | Nguyễn Thị Ngọc Linh | B23DCKD037 | Thiết kế kiến trúc tổng thể hệ thống kho dữ liệu và ứng dụng. Tìm nguồn dữ liệu. Xây dựng, triển khai và khai thác khối đa chiều SSAS. Thiết kế hệ thống View báo cáo và xây dựng Dashboard trực quan trên Streamlit. Thực hiện đối chiếu số liệu, kiểm chứng tính nhất quán giữa SSAS Cube và Streamlit. Tham gia viết báo cáo và trình bày cuối kỳ.|
| 3 | Nguyễn Thị Lương | B23DCKD040 | Thiết kế và triển khai mô hình đa chiều tầng Gold (lược đồ Chòm sao, SCD Type 2, các bảng cầu Bridge). Xây dựng và lập lịch tự động hóa luồng ETL định kỳ bằng Apache Airflow. Tích hợp tự động hóa bước cập nhật khối đa chiều. Tham gia viết báo cáo.|
| 4 | Phan Văn Pháp | B23DCKD049 | Xây dựng CSDL nguồn và kịch bản sinh dữ liệu phát sinh. Phát triển các chức năng Website nghiệp vụ (đăng ký khóa học, xem bài giảng, nộp bài tập). Tham gia viết báo cáo.|
