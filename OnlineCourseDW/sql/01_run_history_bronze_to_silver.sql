/* =============================================================================
   CHẠY TOÀN BỘ LỊCH SỬ TỪ BRONZE -> SILVER
   (Chạy riêng từng khối: 1. Bronze -> Silver; 2. Dịch Python; 3. Silver -> Gold)
   ============================================================================= */
USE OnlineCourseDW;
GO

DECLARE @BatchId NVARCHAR(64);

DECLARE silver_cur CURSOR LOCAL FAST_FORWARD FOR
    SELECT BatchId
    FROM ctl.Batch
    WHERE Status = N'Succeeded'
    ORDER BY
        CASE WHEN BatchType = N'Reference' THEN 0 ELSE 1 END,
        ISNULL(BatchMonth, CAST('1900-01-01' AS DATE)),
        BatchId;

OPEN silver_cur;
FETCH NEXT FROM silver_cur INTO @BatchId;

WHILE @@FETCH_STATUS = 0
BEGIN
    PRINT N'[SILVER] Đang xử lý batch: ' + @BatchId;
    EXEC silver.usp_Transform_Bronze_To_Silver @BatchId = @BatchId;
    FETCH NEXT FROM silver_cur INTO @BatchId;
END;

CLOSE silver_cur;
DEALLOCATE silver_cur;
GO
