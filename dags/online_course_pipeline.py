from datetime import datetime
import pyodbc
from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.operators.python import PythonOperator
import urllib.request

CONN_STR = (
    "DRIVER={ODBC Driver 18 for SQL Server};"
    "SERVER=host.docker.internal,1433;"
    "DATABASE=OnlineCourseDW;"
    "UID=sa;"
    "PWD=Linhmit2005@;"
    "TrustServerCertificate=yes;"
)

def run_stored_proc(proc_name: str, batch_id: str | None = None):
    with pyodbc.connect(CONN_STR, autocommit=True) as conn:
        cursor = conn.cursor()
        if batch_id:
            cursor.execute(
                "SELECT COUNT(1) FROM bronze.SourceRecord WHERE BatchId = ?;",
                batch_id,
            )
            row_count = cursor.fetchone()[0]
            if row_count == 0:
                print(f"Batch '{batch_id}' có 0 dòng trong bronze.SourceRecord. Bỏ qua {proc_name}.")
                return

            print(f"Đang chạy: EXEC {proc_name} @BatchId = '{batch_id}' ({row_count} dòng)")
            cursor.execute(f"EXEC {proc_name} @BatchId = ?;", batch_id)
        else:
            print(f"Đang chạy: EXEC {proc_name}")
            cursor.execute(f"EXEC {proc_name};")
        print(f"Hoàn tất: {proc_name}")

def trigger_ssas_process():
    url = "http://host.docker.internal:5050/process-cube"
    req = urllib.request.Request(url, method="POST")
    with urllib.request.urlopen(req, timeout=600) as resp:
        body = resp.read().decode("utf-8")
        print(body)
        if resp.status != 200:
            raise RuntimeError(f"SSAS process loi (HTTP {resp.status}): {body}")

with DAG(
    dag_id="online_course_dw_pipeline",
    start_date=datetime(2026, 11, 1),
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
    tags=["online_course", "oltp", "dw"],
) as dag:

    extract_oltp = BashOperator(
        task_id="extract_oltp",
        bash_command=(
            "cd /opt/airflow/project/OnlineCourseOLTP && "
            "python3 scripts/extract.py --run-date {{ ds }}"
        ),
    )

    load_bronze = BashOperator(
        task_id="load_bronze",
        bash_command=(
            "cd /opt/airflow/project/OnlineCourseDW && "
            "python3 scripts/load_bronze.py --run-date {{ ds }}"
        ),
    )

    transform_silver = PythonOperator(
        task_id="transform_silver",
        python_callable=run_stored_proc,
        op_kwargs={
            "proc_name": "silver.usp_Transform_Bronze_To_Silver",
            "batch_id": "batch_{{ ds }}",
        },
    )

    transform_gold = PythonOperator(
    task_id="transform_gold",
    python_callable=run_stored_proc,
    op_kwargs={
        "proc_name": "gold.usp_Transform_Silver_To_Gold",
        "batch_id": "batch_{{ ds }}",
    },
)
    
    process_ssas_cube = PythonOperator(
        task_id="process_ssas_cube",
        python_callable=trigger_ssas_process,
    )

    extract_oltp >> load_bronze >> transform_silver >> transform_gold >> process_ssas_cube

