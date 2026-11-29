-- ================================================================
-- 2. Thực thi cho tất cả các batch đã Succeeded
USE OnlineCourseDW;
GO

DECLARE @BatchId NVARCHAR(64);

DECLARE gold_cur CURSOR LOCAL FAST_FORWARD FOR
    SELECT BatchId
    FROM ctl.Batch
    WHERE Status = N'Succeeded'
    ORDER BY
        CASE WHEN BatchType = N'Reference' THEN 0 ELSE 1 END,
        ISNULL(BatchMonth, CAST('1900-01-01' AS DATE)),
        BatchId;

OPEN gold_cur;
FETCH NEXT FROM gold_cur INTO @BatchId;

WHILE @@FETCH_STATUS = 0
BEGIN
    PRINT N'[GOLD] Đang xử lý batch: ' + @BatchId;
    EXEC gold.usp_Transform_Silver_To_Gold @BatchId = @BatchId;
    FETCH NEXT FROM gold_cur INTO @BatchId;
END;

CLOSE gold_cur;
DEALLOCATE gold_cur;

-- Đối chiếu số dòng sau khi nạp xong lịch sử
SELECT N'gold.DimCourse (tên thật)'  AS CheckItem, COUNT_BIG(*) AS Cnt FROM gold.DimCourse WHERE CourseName <> N'[Chưa cập nhật khóa học]'
UNION ALL SELECT N'gold.DimCourse (chưa cập nhật)', COUNT_BIG(*) FROM gold.DimCourse WHERE CourseName = N'[Chưa cập nhật khóa học]'
UNION ALL SELECT N'gold.DimUser (tên thật)',        COUNT_BIG(*) FROM gold.DimUser   WHERE IsCurrent = 1 AND UserName <> N'[Chưa cập nhật hồ sơ]'
UNION ALL SELECT N'gold.DimUser (chưa cập nhật)',   COUNT_BIG(*) FROM gold.DimUser   WHERE IsCurrent = 1 AND UserName = N'[Chưa cập nhật hồ sơ]'
UNION ALL SELECT N'gold.FactEnrollment',            COUNT_BIG(*) FROM gold.FactEnrollment
UNION ALL SELECT N'gold.FactVideoSegment',          COUNT_BIG(*) FROM gold.FactVideoSegment
UNION ALL SELECT N'gold.FactProblemSubmission',     COUNT_BIG(*) FROM gold.FactProblemSubmission
UNION ALL SELECT N'dq.RejectRecord (Silver)',       COUNT_BIG(*) FROM dq.RejectRecord WHERE LayerName = N'Silver';
GO