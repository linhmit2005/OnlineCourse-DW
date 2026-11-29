USE OnlineCourseDW;
GO

/* =============================================================================
   gold.usp_Transform_Silver_To_Gold  (Bản chuẩn cho vận hành tự động / Airflow)

   Mỗi lần chạy xử lý MỘT BatchId (Idempotent - chạy lại an toàn):
     - Batch Reference (vd REF_2020): nạp Dim + Bridge
         DimUser (SCD2 + tự nâng cấp Inferred Member tại chỗ),
         DimTeacher (SCD2), DimCourse, DimSchool, DimField, DimResource,
         DimProblem, BridgeCourseTeacher/School/Field/Resource/Problem
     - Batch Event (vd batch_2020-10-05): nạp DimDate, Inferred Member (nếu
       Event đến trước Reference), FactEnrollment, FactProblemSubmission,
       FactVideoSegment.

   Cách gọi:
     EXEC gold.usp_Transform_Silver_To_Gold @BatchId = N'REF_2020';
     EXEC gold.usp_Transform_Silver_To_Gold @BatchId = N'batch_2020-10-05';
   ============================================================================= */
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

CREATE OR ALTER PROCEDURE gold.usp_Transform_Silver_To_Gold
    @BatchId NVARCHAR(64)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    SET ARITHABORT ON;   -- bắt buộc khi ghi vào bảng có filtered index (UX_*_Current)

    DECLARE @n BIGINT;
    DECLARE @Has BIT = 0;
    DECLARE @Now DATETIME2(0)           = SYSUTCDATETIME();
    DECLARE @Epoch DATETIME2(0)         = CAST('1900-01-01' AS DATETIME2(0));
    DECLARE @EndOfTime DATETIME2(0)     = CAST('9999-12-31' AS DATETIME2(0));
    DECLARE @InferredUserHash BINARY(32) = HASHBYTES('SHA2_256', N'<inferred>');

    DECLARE @Summary TABLE
    (
        ObjectName   NVARCHAR(64) NOT NULL,
        Action       NVARCHAR(40) NOT NULL,
        RowsAffected BIGINT       NOT NULL
    );

    BEGIN TRY
        -- ====================================================================
        -- 0. KIỂM TRA ĐẦU VÀO
        -- ====================================================================
        IF NOT EXISTS (SELECT 1 FROM ctl.Batch WHERE BatchId = @BatchId AND Status = N'Succeeded')
            THROW 50011, N'BatchId không tồn tại hoặc chưa Succeeded trong ctl.Batch.', 1;

        IF EXISTS (SELECT 1 FROM silver.UserProfile       WHERE BatchId = @BatchId) SET @Has = 1;
        IF EXISTS (SELECT 1 FROM silver.Course            WHERE BatchId = @BatchId) SET @Has = 1;
        IF EXISTS (SELECT 1 FROM silver.Teacher           WHERE BatchId = @BatchId) SET @Has = 1;
        IF EXISTS (SELECT 1 FROM silver.School            WHERE BatchId = @BatchId) SET @Has = 1;
        IF EXISTS (SELECT 1 FROM silver.ExerciseProblem   WHERE BatchId = @BatchId) SET @Has = 1;
        IF EXISTS (SELECT 1 FROM silver.Enrollment        WHERE BatchId = @BatchId) SET @Has = 1;
        IF EXISTS (SELECT 1 FROM silver.ProblemSubmission WHERE BatchId = @BatchId) SET @Has = 1;
        IF EXISTS (SELECT 1 FROM silver.VideoSegment      WHERE BatchId = @BatchId) SET @Has = 1;

        IF @Has = 0
            THROW 50012, N'Batch chưa có dữ liệu ở Silver.', 1;

        BEGIN TRAN;

        -- Làm sạch Fact của chính batch này để chạy lại (Airflow retry) an toàn
        DELETE FROM gold.FactVideoSegment      WHERE BatchId = @BatchId;
        DELETE FROM gold.FactProblemSubmission WHERE BatchId = @BatchId;
        DELETE FROM gold.FactEnrollment        WHERE BatchId = @BatchId;

        -- ====================================================================
        -- A. DIMENSION TỪ BATCH REFERENCE
        -- ====================================================================

        -- A1. DimUser (SCD2 + nâng cấp Inferred Member tại chỗ)
        IF EXISTS (SELECT 1 FROM silver.UserProfile WHERE BatchId = @BatchId)
        BEGIN
            CREATE TABLE #SrcUser
            (
                UserId        NVARCHAR(64)  NOT NULL PRIMARY KEY,
                UserName      NVARCHAR(256) NULL,   -- hiển thị: Latinh nếu có, không thì chữ Trung
                Gender        SMALLINT      NULL,
                SchoolText    NVARCHAR(512) NULL,   -- hiển thị: Latinh nếu có, không thì chữ Trung
                YearOfBirth   SMALLINT      NULL,
                AttributeHash BINARY(32)    NOT NULL -- băm trên giá trị GỐC
            );

            INSERT INTO #SrcUser (UserId, UserName, Gender, SchoolText, YearOfBirth, AttributeHash)
            SELECT
                p.UserId,
                COALESCE(NULLIF(LTRIM(RTRIM(p.NameEnglish)), N''), p.UserName),
                p.Gender,
                COALESCE(NULLIF(LTRIM(RTRIM(p.SchoolNameEnglish)), N''), p.SchoolName),
                p.YearOfBirth,
                HASHBYTES('SHA2_256', CONCAT(
                    ISNULL(p.UserName, N'<null>'), N'|',
                    ISNULL(CAST(p.Gender AS NVARCHAR(10)), N'<null>'), N'|',
                    ISNULL(p.SchoolName, N'<null>'), N'|',
                    ISNULL(CAST(p.YearOfBirth AS NVARCHAR(10)), N'<null>')))
            FROM silver.UserProfile AS p
            WHERE p.BatchId = @BatchId;

            -- Bước 1: Nếu User đang là Inferred Member -> ghi đè thông tin thật tại chỗ
            --         để giữ nguyên UserKey cho các Fact cũ và không tạo version SCD2 rác
            UPDATE d
            SET d.UserName      = s.UserName,
                d.Gender        = s.Gender,
                d.SchoolText    = s.SchoolText,
                d.YearOfBirth   = s.YearOfBirth,
                d.AttributeHash = s.AttributeHash
            FROM gold.DimUser AS d
            INNER JOIN #SrcUser AS s ON s.UserId = d.UserId
            WHERE d.IsCurrent = 1
              AND d.AttributeHash = @InferredUserHash;
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimUser', N'enriched (inferred -> real)', @n);

            CREATE TABLE #ExpiredUser (UserId NVARCHAR(64) NOT NULL PRIMARY KEY);

            -- Bước 2: Đóng version cũ khi thuộc tính gốc của hồ sơ thật thay đổi
            UPDATE d
            SET d.IsCurrent  = 0,
                d.ValidToUtc = CASE WHEN @Now > d.ValidFromUtc THEN @Now
                                    ELSE DATEADD(SECOND, 1, d.ValidFromUtc) END
            OUTPUT inserted.UserId INTO #ExpiredUser (UserId)
            FROM gold.DimUser AS d
            INNER JOIN #SrcUser AS s ON s.UserId = d.UserId
            WHERE d.IsCurrent = 1 AND d.AttributeHash <> s.AttributeHash;
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimUser', N'expired (SCD2)', @n);

            -- Bước 3: Thêm user mới và version mới
            INSERT INTO gold.DimUser
                (UserId, UserName, Gender, SchoolText, YearOfBirth, ValidFromUtc, ValidToUtc, IsCurrent, AttributeHash)
            SELECT
                s.UserId, s.UserName, s.Gender, s.SchoolText, s.YearOfBirth,
                CASE WHEN ex.UserId IS NOT NULL THEN @Now ELSE @Epoch END,
                @EndOfTime, 1, s.AttributeHash
            FROM #SrcUser AS s
            LEFT JOIN #ExpiredUser AS ex ON ex.UserId = s.UserId
            WHERE NOT EXISTS (SELECT 1 FROM gold.DimUser AS c WHERE c.UserId = s.UserId AND c.IsCurrent = 1);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimUser', N'inserted', @n);

            -- Bước 4: Bản dịch bổ sung sau: ghi đè dòng hiện tại, không tạo version
            UPDATE d
            SET d.UserName = s.UserName, d.SchoolText = s.SchoolText
            FROM gold.DimUser AS d
            INNER JOIN #SrcUser AS s ON s.UserId = d.UserId
            WHERE d.IsCurrent = 1
              AND EXISTS (SELECT s.UserName, s.SchoolText EXCEPT SELECT d.UserName, d.SchoolText);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimUser', N'updated (tên hiển thị)', @n);

            DROP TABLE #ExpiredUser;
            DROP TABLE #SrcUser;
        END;

        -- A2. DimTeacher (SCD2)
        IF EXISTS (SELECT 1 FROM silver.Teacher WHERE BatchId = @BatchId)
        BEGIN
            CREATE TABLE #SrcTeacher
            (
                TeacherId        NVARCHAR(64)  NOT NULL PRIMARY KEY,
                TeacherName      NVARCHAR(256) NULL,   -- giữ bản gốc
                NameEnglish      NVARCHAR(256) NULL,   -- Latinh nếu có, không thì chữ Trung
                JobTitle         NVARCHAR(512) NULL,
                OrganizationName NVARCHAR(512) NULL,
                About            NVARCHAR(MAX) NULL,
                AttributeHash    BINARY(32)    NOT NULL
            );

            INSERT INTO #SrcTeacher
                (TeacherId, TeacherName, NameEnglish, JobTitle, OrganizationName, About, AttributeHash)
            SELECT
                t.TeacherId,
                t.TeacherName,
                COALESCE(NULLIF(LTRIM(RTRIM(t.NameEnglish)), N''), t.TeacherName),
                t.JobTitle,
                t.OrganizationName,
                t.About,
                HASHBYTES('SHA2_256', CONCAT(
                    ISNULL(t.TeacherName, N'<null>'), N'|',
                    ISNULL(t.JobTitle, N'<null>'), N'|',
                    ISNULL(t.OrganizationName, N'<null>'), N'|',
                    ISNULL(t.About, N'<null>')))
            FROM silver.Teacher AS t
            WHERE t.BatchId = @BatchId;

            CREATE TABLE #ExpiredTeacher (TeacherId NVARCHAR(64) NOT NULL PRIMARY KEY);

            UPDATE d
            SET d.IsCurrent  = 0,
                d.ValidToUtc = CASE WHEN @Now > d.ValidFromUtc THEN @Now
                                    ELSE DATEADD(SECOND, 1, d.ValidFromUtc) END
            OUTPUT inserted.TeacherId INTO #ExpiredTeacher (TeacherId)
            FROM gold.DimTeacher AS d
            INNER JOIN #SrcTeacher AS s ON s.TeacherId = d.TeacherId
            WHERE d.IsCurrent = 1 AND d.AttributeHash <> s.AttributeHash;
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimTeacher', N'expired (SCD2)', @n);

            INSERT INTO gold.DimTeacher
                (TeacherId, TeacherName, NameEnglish, JobTitle, OrganizationName, About,
                 ValidFromUtc, ValidToUtc, IsCurrent, AttributeHash)
            SELECT
                s.TeacherId, s.TeacherName, s.NameEnglish, s.JobTitle, s.OrganizationName, s.About,
                CASE WHEN ex.TeacherId IS NOT NULL THEN @Now ELSE @Epoch END,
                @EndOfTime, 1, s.AttributeHash
            FROM #SrcTeacher AS s
            LEFT JOIN #ExpiredTeacher AS ex ON ex.TeacherId = s.TeacherId
            WHERE NOT EXISTS (SELECT 1 FROM gold.DimTeacher AS c WHERE c.TeacherId = s.TeacherId AND c.IsCurrent = 1);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimTeacher', N'inserted', @n);

            UPDATE d
            SET d.NameEnglish = s.NameEnglish
            FROM gold.DimTeacher AS d
            INNER JOIN #SrcTeacher AS s ON s.TeacherId = d.TeacherId
            WHERE d.IsCurrent = 1
              AND EXISTS (SELECT s.NameEnglish EXCEPT SELECT d.NameEnglish);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimTeacher', N'updated (tên hiển thị)', @n);

            DROP TABLE #ExpiredTeacher;
            DROP TABLE #SrcTeacher;

            -- Bridge đang trỏ tới version cũ thì chuyển sang version hiện tại
            UPDATE b
            SET b.TeacherKey = cur.TeacherKey
            FROM gold.BridgeCourseTeacher AS b
            INNER JOIN gold.DimTeacher AS old ON old.TeacherKey = b.TeacherKey AND old.IsCurrent = 0
            INNER JOIN gold.DimTeacher AS cur ON cur.TeacherId = old.TeacherId AND cur.IsCurrent = 1
            WHERE NOT EXISTS
                  (SELECT 1 FROM gold.BridgeCourseTeacher AS b2
                   WHERE b2.CourseKey = b.CourseKey AND b2.TeacherKey = cur.TeacherKey);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.BridgeCourseTeacher', N're-pointed (SCD2)', @n);
        END;

        -- A3. DimCourse (SCD1 - tự động cập nhật đè nếu trước đó là Inferred Member)
        IF EXISTS (SELECT 1 FROM silver.Course WHERE BatchId = @BatchId)
        BEGIN
            UPDATE d
            SET d.CourseName = s.CourseName, d.Prerequisites = s.Prerequisites, d.About = s.About
            FROM gold.DimCourse AS d
            INNER JOIN
            (
                SELECT c.CourseId,
                       COALESCE(NULLIF(LTRIM(RTRIM(c.NameEnglish)), N''), c.CourseName) AS CourseName,
                       c.Prerequisites, c.About
                FROM silver.Course AS c
                WHERE c.BatchId = @BatchId
            ) AS s ON s.CourseId = d.CourseId
            WHERE EXISTS (SELECT s.CourseName, s.Prerequisites, s.About
                          EXCEPT
                          SELECT d.CourseName, d.Prerequisites, d.About);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimCourse', N'updated', @n);

            INSERT INTO gold.DimCourse (CourseId, CourseName, Prerequisites, About)
            SELECT c.CourseId,
                   COALESCE(NULLIF(LTRIM(RTRIM(c.NameEnglish)), N''), c.CourseName),
                   c.Prerequisites, c.About
            FROM silver.Course AS c
            WHERE c.BatchId = @BatchId
              AND NOT EXISTS (SELECT 1 FROM gold.DimCourse AS d WHERE d.CourseId = c.CourseId);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimCourse', N'inserted', @n);
        END;

        -- A4. DimSchool (SCD1)
        IF EXISTS (SELECT 1 FROM silver.School WHERE BatchId = @BatchId)
        BEGIN
            UPDATE d
            SET d.SchoolName = s.SchoolName, d.NameEnglish = s.NameEnglish,
                d.Sign = s.Sign, d.Motto = s.Motto, d.About = s.About
            FROM gold.DimSchool AS d
            INNER JOIN
            (
                SELECT x.SchoolId, x.SchoolName,
                       COALESCE(NULLIF(LTRIM(RTRIM(x.NameEnglish)), N''), x.SchoolName) AS NameEnglish,
                       x.Sign, x.Motto, x.About
                FROM silver.School AS x
                WHERE x.BatchId = @BatchId
            ) AS s ON s.SchoolId = d.SchoolId
            WHERE EXISTS (SELECT s.SchoolName, s.NameEnglish, s.Sign, s.Motto, s.About
                          EXCEPT
                          SELECT d.SchoolName, d.NameEnglish, d.Sign, d.Motto, d.About);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimSchool', N'updated', @n);

            INSERT INTO gold.DimSchool (SchoolId, SchoolName, NameEnglish, Sign, Motto, About)
            SELECT x.SchoolId, x.SchoolName,
                   COALESCE(NULLIF(LTRIM(RTRIM(x.NameEnglish)), N''), x.SchoolName),
                   x.Sign, x.Motto, x.About
            FROM silver.School AS x
            WHERE x.BatchId = @BatchId
              AND NOT EXISTS (SELECT 1 FROM gold.DimSchool AS d WHERE d.SchoolId = x.SchoolId);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimSchool', N'inserted', @n);
        END;

        -- A5. DimField
        IF EXISTS (SELECT 1 FROM silver.CourseField WHERE BatchId = @BatchId)
        BEGIN
            SELECT q.OrigName, q.DisplayName
            INTO #SrcField
            FROM
            (
                SELECT s.OrigName, s.DisplayName,
                       ROW_NUMBER() OVER (PARTITION BY s.DisplayName ORDER BY s.OrigName) AS rn
                FROM
                (
                    SELECT DISTINCT cf.FieldName AS OrigName,
                           COALESCE(NULLIF(LTRIM(RTRIM(cf.NameEnglish)), N''), cf.FieldName) AS DisplayName
                    FROM silver.CourseField AS cf
                    WHERE cf.BatchId = @BatchId
                ) AS s
            ) AS q
            WHERE q.rn = 1;

            UPDATE f
            SET f.FieldName = s.DisplayName
            FROM gold.DimField AS f
            INNER JOIN #SrcField AS s ON s.OrigName = f.FieldName
            WHERE s.DisplayName <> s.OrigName
              AND NOT EXISTS (SELECT 1 FROM gold.DimField AS f2 WHERE f2.FieldName = s.DisplayName);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimField', N'renamed (Latinh)', @n);

            INSERT INTO gold.DimField (FieldName)
            SELECT s.DisplayName
            FROM #SrcField AS s
            WHERE NOT EXISTS (SELECT 1 FROM gold.DimField AS f WHERE f.FieldName = s.DisplayName);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimField', N'inserted', @n);

            DROP TABLE #SrcField;
        END;

        -- A6. DimResource (SCD1 - tự động cập nhật đè nếu trước đó là Inferred Member)
        IF EXISTS (SELECT 1 FROM silver.CourseResource WHERE BatchId = @BatchId)
        BEGIN
            SELECT q.ResourceId, q.ResourceType, q.ResourceName, q.Chapter
            INTO #SrcResource
            FROM
            (
                SELECT
                    r.ResourceId,
                    r.ResourceType,
                    r.Chapter,
                    LEFT(COALESCE(
                        CASE WHEN t3.TitleText IS NOT NULL AND t3.TitleText NOT IN (N'default', N'Video') THEN t3.TitleText END,
                        CASE WHEN t2.TitleText IS NOT NULL AND t2.TitleText NOT IN (N'default', N'Video') THEN t2.TitleText END,
                        t1.TitleText), 1000) AS ResourceName,
                    ROW_NUMBER() OVER (PARTITION BY r.ResourceId ORDER BY r.CourseId, r.ResourceOrdinal) AS rn
                FROM silver.CourseResource AS r
                LEFT JOIN silver.CourseResourceTitle AS t1
                       ON t1.BatchId = r.BatchId AND t1.CourseId = r.CourseId
                      AND t1.ResourceOrdinal = r.ResourceOrdinal AND t1.TitleOrdinal = 1
                LEFT JOIN silver.CourseResourceTitle AS t2
                       ON t2.BatchId = r.BatchId AND t2.CourseId = r.CourseId
                      AND t2.ResourceOrdinal = r.ResourceOrdinal AND t2.TitleOrdinal = 2
                LEFT JOIN silver.CourseResourceTitle AS t3
                       ON t3.BatchId = r.BatchId AND t3.CourseId = r.CourseId
                      AND t3.ResourceOrdinal = r.ResourceOrdinal AND t3.TitleOrdinal = 3
                WHERE r.BatchId = @BatchId
            ) AS q
            WHERE q.rn = 1;

            UPDATE d
            SET d.ResourceType = s.ResourceType, d.ResourceName = s.ResourceName, d.Chapter = s.Chapter
            FROM gold.DimResource AS d
            INNER JOIN #SrcResource AS s ON s.ResourceId = d.ResourceId
            WHERE EXISTS (SELECT s.ResourceType, s.ResourceName, s.Chapter
                          EXCEPT
                          SELECT d.ResourceType, d.ResourceName, d.Chapter);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimResource', N'updated', @n);

            INSERT INTO gold.DimResource (ResourceId, ResourceType, ResourceName, Chapter)
            SELECT s.ResourceId, s.ResourceType, s.ResourceName, s.Chapter
            FROM #SrcResource AS s
            WHERE NOT EXISTS (SELECT 1 FROM gold.DimResource AS d WHERE d.ResourceId = s.ResourceId);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimResource', N'inserted', @n);

            DROP TABLE #SrcResource;
        END;

        -- A7. DimProblem
        IF EXISTS (SELECT 1 FROM silver.ExerciseProblem WHERE BatchId = @BatchId)
        BEGIN
            INSERT INTO gold.DimProblem (ProblemId)
            SELECT DISTINCT ep.ProblemId
            FROM silver.ExerciseProblem AS ep
            WHERE ep.BatchId = @BatchId
              AND NOT EXISTS (SELECT 1 FROM gold.DimProblem AS p WHERE p.ProblemId = ep.ProblemId);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimProblem', N'inserted', @n);
        END;

        -- ====================================================================
        -- A8. BRIDGE (chỉ thêm cặp còn thiếu, không xóa)
        -- ====================================================================
        INSERT INTO gold.BridgeCourseTeacher (CourseKey, TeacherKey)
        SELECT DISTINCT c.CourseKey, t.TeacherKey
        FROM silver.CourseTeacher AS ct
        INNER JOIN gold.DimCourse  AS c ON c.CourseId = ct.CourseId
        INNER JOIN gold.DimTeacher AS t ON t.TeacherId = ct.TeacherId AND t.IsCurrent = 1
        WHERE ct.BatchId = @BatchId
          AND NOT EXISTS (SELECT 1 FROM gold.BridgeCourseTeacher AS b
                          WHERE b.CourseKey = c.CourseKey AND b.TeacherKey = t.TeacherKey);
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary VALUES (N'gold.BridgeCourseTeacher', N'inserted', @n);

        INSERT INTO gold.BridgeCourseSchool (CourseKey, SchoolKey)
        SELECT DISTINCT c.CourseKey, s.SchoolKey
        FROM silver.CourseSchool AS cs
        INNER JOIN gold.DimCourse AS c ON c.CourseId = cs.CourseId
        INNER JOIN gold.DimSchool AS s ON s.SchoolId = cs.SchoolId
        WHERE cs.BatchId = @BatchId
          AND NOT EXISTS (SELECT 1 FROM gold.BridgeCourseSchool AS b
                          WHERE b.CourseKey = c.CourseKey AND b.SchoolKey = s.SchoolKey);
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary VALUES (N'gold.BridgeCourseSchool', N'inserted', @n);

        INSERT INTO gold.BridgeCourseField (CourseKey, FieldKey)
        SELECT DISTINCT c.CourseKey, f.FieldKey
        FROM silver.CourseField AS cf
        INNER JOIN gold.DimCourse AS c ON c.CourseId = cf.CourseId
        INNER JOIN gold.DimField  AS f
                ON f.FieldName = COALESCE(NULLIF(LTRIM(RTRIM(cf.NameEnglish)), N''), cf.FieldName)
        WHERE cf.BatchId = @BatchId
          AND NOT EXISTS (SELECT 1 FROM gold.BridgeCourseField AS b
                          WHERE b.CourseKey = c.CourseKey AND b.FieldKey = f.FieldKey);
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary VALUES (N'gold.BridgeCourseField', N'inserted', @n);

        INSERT INTO gold.BridgeCourseResource (CourseKey, ResourceKey)
        SELECT DISTINCT c.CourseKey, r.ResourceKey
        FROM silver.CourseResource AS cr
        INNER JOIN gold.DimCourse   AS c ON c.CourseId = cr.CourseId
        INNER JOIN gold.DimResource AS r ON r.ResourceId = cr.ResourceId
        WHERE cr.BatchId = @BatchId
          AND NOT EXISTS (SELECT 1 FROM gold.BridgeCourseResource AS b
                          WHERE b.CourseKey = c.CourseKey AND b.ResourceKey = r.ResourceKey);
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary VALUES (N'gold.BridgeCourseResource', N'inserted', @n);

        INSERT INTO gold.BridgeCourseProblem (CourseKey, ProblemKey)
        SELECT DISTINCT c.CourseKey, p.ProblemKey
        FROM silver.CourseResource AS cr
        INNER JOIN silver.ExerciseProblem AS ep ON ep.BatchId = cr.BatchId AND ep.ExerciseId = cr.ResourceId
        INNER JOIN gold.DimCourse  AS c ON c.CourseId = cr.CourseId
        INNER JOIN gold.DimProblem AS p ON p.ProblemId = ep.ProblemId
        WHERE cr.BatchId = @BatchId AND cr.ResourceType = N'exercise'
          AND NOT EXISTS (SELECT 1 FROM gold.BridgeCourseProblem AS b
                          WHERE b.CourseKey = c.CourseKey AND b.ProblemKey = p.ProblemKey);
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary VALUES (N'gold.BridgeCourseProblem', N'inserted', @n);

        -- ====================================================================
        -- B. EVENT: Inferred Members (nhãn tạm rõ ràng), DimDate, Fact
        -- ====================================================================
        IF EXISTS (SELECT 1 FROM silver.Enrollment        WHERE BatchId = @BatchId)
        OR EXISTS (SELECT 1 FROM silver.ProblemSubmission WHERE BatchId = @BatchId)
        OR EXISTS (SELECT 1 FROM silver.VideoSegment      WHERE BatchId = @BatchId)
        BEGIN
            -- B1. Thành viên suy diễn (Inferred Member) cho luồng tự động hóa:
            --     Khi Reference thật về sau ở phần A, dòng này sẽ tự động được làm giàu tại chỗ.
            INSERT INTO gold.DimUser
                (UserId, UserName, Gender, SchoolText, YearOfBirth, ValidFromUtc, ValidToUtc, IsCurrent, AttributeHash)
            SELECT x.UserId, N'[Chưa cập nhật hồ sơ]', CAST(0 AS SMALLINT), NULL, NULL,
                   @Epoch, @EndOfTime, 1, @InferredUserHash
            FROM
            (
                SELECT UserId FROM silver.Enrollment        WHERE BatchId = @BatchId
                UNION
                SELECT UserId FROM silver.ProblemSubmission WHERE BatchId = @BatchId
                UNION
                SELECT UserId FROM silver.VideoSegment      WHERE BatchId = @BatchId
            ) AS x
            WHERE NOT EXISTS (SELECT 1 FROM gold.DimUser AS d WHERE d.UserId = x.UserId AND d.IsCurrent = 1);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimUser', N'inferred members', @n);

            INSERT INTO gold.DimCourse (CourseId, CourseName, Prerequisites, About)
            SELECT DISTINCT e.CourseId, N'[Chưa cập nhật khóa học]', NULL, NULL
            FROM silver.Enrollment AS e
            WHERE e.BatchId = @BatchId
              AND NOT EXISTS (SELECT 1 FROM gold.DimCourse AS c WHERE c.CourseId = e.CourseId);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimCourse', N'inferred members', @n);

            INSERT INTO gold.DimProblem (ProblemId)
            SELECT DISTINCT s.ProblemId
            FROM silver.ProblemSubmission AS s
            WHERE s.BatchId = @BatchId
              AND NOT EXISTS (SELECT 1 FROM gold.DimProblem AS p WHERE p.ProblemId = s.ProblemId);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimProblem', N'inferred members', @n);

            INSERT INTO gold.DimResource (ResourceId, ResourceType, ResourceName, Chapter)
            SELECT DISTINCT v.VideoId, N'video', N'[Chưa cập nhật tài nguyên]', NULL
            FROM silver.VideoSegment AS v
            WHERE v.BatchId = @BatchId
              AND NOT EXISTS (SELECT 1 FROM gold.DimResource AS r WHERE r.ResourceId = v.VideoId);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimResource', N'inferred members', @n);

            -- B2. DimDate: các ngày xuất hiện trong batch
            ;WITH Dates AS
            (
                SELECT CAST(EnrollmentAt AS DATE) AS d FROM silver.Enrollment        WHERE BatchId = @BatchId
                UNION
                SELECT CAST(SubmitTime   AS DATE)      FROM silver.ProblemSubmission WHERE BatchId = @BatchId
                UNION
                SELECT CAST(EventTimeUtc AS DATE)      FROM silver.VideoSegment      WHERE BatchId = @BatchId
            )
            INSERT INTO gold.DimDate
                (DateKey, DateValue, CalendarYear, CalendarQuarter, CalendarMonth, MonthName,
                 DayOfMonth, DayOfWeek, IsWeekend)
            SELECT
                CONVERT(INT, CONVERT(CHAR(8), x.d, 112)),
                x.d,
                YEAR(x.d),
                DATEPART(QUARTER, x.d),
                MONTH(x.d),
                CHOOSE(MONTH(x.d), N'January', N'February', N'March', N'April', N'May', N'June',
                                   N'July', N'August', N'September', N'October', N'November', N'December'),
                DAY(x.d),
                w.dow,                                  -- 1 = Thứ Hai ... 7 = Chủ Nhật
                CASE WHEN w.dow IN (6, 7) THEN 1 ELSE 0 END
            FROM Dates AS x
            CROSS APPLY (SELECT (DATEDIFF(DAY, CAST('19000101' AS DATE), x.d) % 7) + 1 AS dow) AS w
            WHERE NOT EXISTS (SELECT 1 FROM gold.DimDate AS dd WHERE dd.DateValue = x.d);
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.DimDate', N'inserted', @n);

            -- B3. FactEnrollment
            INSERT INTO gold.FactEnrollment
                (BatchId, SourceRecordId, EventOrdinal, DateKey, EventDateTime, UserKey, CourseKey)
            SELECT
                e.BatchId, e.SourceRecordId, e.EventOrdinal,
                CONVERT(INT, CONVERT(CHAR(8), e.EnrollmentAt, 112)),
                e.EnrollmentAt, u.UserKey, c.CourseKey
            FROM silver.Enrollment AS e
            INNER JOIN gold.DimUser   AS u ON u.UserId = e.UserId AND u.IsCurrent = 1
            INNER JOIN gold.DimCourse AS c ON c.CourseId = e.CourseId
            WHERE e.BatchId = @BatchId;
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.FactEnrollment', N'silver rows',
                (SELECT COUNT_BIG(*) FROM silver.Enrollment WHERE BatchId = @BatchId));
            INSERT INTO @Summary VALUES (N'gold.FactEnrollment', N'inserted', @n);

            -- B4. FactProblemSubmission
            INSERT INTO gold.FactProblemSubmission
                (BatchId, SourceRecordId, DateKey, SubmitTime, UserKey, ProblemKey, IsCorrect, Attempts, Score)
            SELECT
                s.BatchId, s.SourceRecordId,
                CONVERT(INT, CONVERT(CHAR(8), s.SubmitTime, 112)),
                s.SubmitTime, u.UserKey, p.ProblemKey, s.IsCorrect, s.Attempts, s.Score
            FROM silver.ProblemSubmission AS s
            INNER JOIN gold.DimUser    AS u ON u.UserId = s.UserId AND u.IsCurrent = 1
            INNER JOIN gold.DimProblem AS p ON p.ProblemId = s.ProblemId
            WHERE s.BatchId = @BatchId;
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.FactProblemSubmission', N'silver rows',
                (SELECT COUNT_BIG(*) FROM silver.ProblemSubmission WHERE BatchId = @BatchId));
            INSERT INTO @Summary VALUES (N'gold.FactProblemSubmission', N'inserted', @n);

            -- B5. FactVideoSegment
            INSERT INTO gold.FactVideoSegment
                (BatchId, SourceRecordId, SequenceIndex, SegmentIndex, DateKey, EventTimeUtc,
                 UserKey, ResourceKey, StartPoint, EndPoint, Speed)
            SELECT
                v.BatchId, v.SourceRecordId, v.SequenceIndex, v.SegmentIndex,
                CONVERT(INT, CONVERT(CHAR(8), v.EventTimeUtc, 112)),
                v.EventTimeUtc, u.UserKey, r.ResourceKey, v.StartPoint, v.EndPoint, v.Speed
            FROM silver.VideoSegment AS v
            INNER JOIN gold.DimUser     AS u ON u.UserId = v.UserId AND u.IsCurrent = 1
            INNER JOIN gold.DimResource AS r ON r.ResourceId = v.VideoId
            WHERE v.BatchId = @BatchId;
            SET @n = @@ROWCOUNT;
            INSERT INTO @Summary VALUES (N'gold.FactVideoSegment', N'silver rows',
                (SELECT COUNT_BIG(*) FROM silver.VideoSegment WHERE BatchId = @BatchId));
            INSERT INTO @Summary VALUES (N'gold.FactVideoSegment', N'inserted', @n);
        END;

        COMMIT TRAN;

        SELECT @BatchId AS BatchId, ObjectName, Action, RowsAffected
        FROM @Summary
        WHERE RowsAffected > 0
        ORDER BY ObjectName, Action;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0
            ROLLBACK TRAN;
        THROW;
    END CATCH
END;
GO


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

