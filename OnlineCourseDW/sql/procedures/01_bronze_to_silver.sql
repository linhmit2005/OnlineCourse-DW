USE OnlineCourseDW;
GO

/* =============================================================================
   silver.usp_Transform_Bronze_To_Silver  (Bản Full DQ & Chuẩn hóa - Đã sửa BIN2 & ISJSON)

   Cách dùng: mỗi lần chạy xử lý MỘT BatchId (Idempotent - chạy lại an toàn).
     - Batch Reference: nạp UserProfile, Course, Teacher, School, CourseField,
       CourseTeacher, CourseSchool, CourseResource(+Title), ExerciseProblem,
       VideoIdCcid.
     - Batch Event: nạp Enrollment, ProblemSubmission, VideoSegment.
     - Mọi bản ghi vi phạm DQ không thể chuẩn hóa sẽ được cách ly vào dq.RejectRecord.

   EXEC silver.usp_Transform_Bronze_To_Silver @BatchId = N'REF_2020';
   EXEC silver.usp_Transform_Bronze_To_Silver @BatchId = N'batch_2020-05';
   ============================================================================= */
CREATE OR ALTER PROCEDURE silver.usp_Transform_Bronze_To_Silver
    @BatchId NVARCHAR(64)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @n BIGINT, @rej BIGINT;
    DECLARE @MinValidTime DATETIME2(0) = CAST('2015-01-01 00:00:00' AS DATETIME2(0));
    DECLARE @MaxValidTime DATETIME2(0) = DATEADD(DAY, 1, CAST(SYSUTCDATETIME() AS DATETIME2(0)));

    DECLARE @Summary TABLE
    (
        TableName     NVARCHAR(64) NOT NULL,
        SourceName    NVARCHAR(64) NOT NULL,
        BronzeRecords BIGINT       NOT NULL,
        SilverRows    BIGINT       NOT NULL,
        RejectedRows  BIGINT       NOT NULL DEFAULT (0)
    );

    BEGIN TRY
        IF NOT EXISTS (SELECT 1 FROM ctl.Batch WHERE BatchId = @BatchId AND Status = N'Succeeded')
            THROW 50001, N'BatchId không tồn tại hoặc chưa Succeeded trong ctl.Batch.', 1;

        IF NOT EXISTS (SELECT 1 FROM bronze.SourceRecord WHERE BatchId = @BatchId)
            THROW 50002, N'BatchId không có dòng nào trong bronze.SourceRecord.', 1;

        BEGIN TRAN;

        -- ====================================================================
        -- 1. XÓA DỮ LIỆU CŨ CỦA BATCH (chạy lại được nhiều lần)
        --    Thứ tự: log DQ Silver -> bảng con -> bảng cha (theo FOREIGN KEY).
        -- ====================================================================
        DELETE FROM dq.RejectRecord            WHERE BatchId = @BatchId AND LayerName = N'Silver';
        DELETE FROM silver.CourseResourceTitle WHERE BatchId = @BatchId;
        DELETE FROM silver.CourseResource      WHERE BatchId = @BatchId;
        DELETE FROM silver.CourseField         WHERE BatchId = @BatchId;
        DELETE FROM silver.CourseTeacher       WHERE BatchId = @BatchId;
        DELETE FROM silver.CourseSchool        WHERE BatchId = @BatchId;
        DELETE FROM silver.VideoIdCcid         WHERE BatchId = @BatchId;
        DELETE FROM silver.ExerciseProblem     WHERE BatchId = @BatchId;
        DELETE FROM silver.VideoSegment        WHERE BatchId = @BatchId;
        DELETE FROM silver.ProblemSubmission   WHERE BatchId = @BatchId;
        DELETE FROM silver.Enrollment          WHERE BatchId = @BatchId;
        DELETE FROM silver.School              WHERE BatchId = @BatchId;
        DELETE FROM silver.Teacher             WHERE BatchId = @BatchId;
        DELETE FROM silver.Course              WHERE BatchId = @BatchId;
        DELETE FROM silver.UserProfile         WHERE BatchId = @BatchId;

        -- ====================================================================
        -- 2. REFERENCE: các bảng thực thể (JSON) + Chuẩn hóa + Full DQ
        -- ====================================================================

        -- 2.1 UserProfile (user_profiles.jsonl)
        DROP TABLE IF EXISTS #SrcUser;
        SELECT
            b.SourceRecordId,
            NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.UserId, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'')   AS UserId,
            NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.UserName, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'') AS UserName,
            CASE
                WHEN TRY_CONVERT(SMALLINT, NULLIF(LTRIM(RTRIM(j.Gender)), N'')) IN (0, 1, 2)
                THEN TRY_CONVERT(SMALLINT, NULLIF(LTRIM(RTRIM(j.Gender)), N''))
                ELSE CAST(0 AS SMALLINT)
            END AS Gender,
            CASE
                WHEN LOWER(LTRIM(RTRIM(ISNULL(j.SchoolName, N'')))) IN (N'', N'null', N'none', N'n/a', N'nan') THEN NULL
                ELSE LTRIM(RTRIM(REPLACE(REPLACE(j.SchoolName, CHAR(13), N' '), CHAR(10), N' ')))
            END AS SchoolName,
            CASE
                WHEN TRY_CONVERT(SMALLINT, NULLIF(LTRIM(RTRIM(j.YearOfBirth)), N'')) BETWEEN 1940 AND 2020
                THEN TRY_CONVERT(SMALLINT, NULLIF(LTRIM(RTRIM(j.YearOfBirth)), N''))
                ELSE NULL
            END AS YearOfBirth,
            ROW_NUMBER() OVER (
                PARTITION BY NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.UserId, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'')
                ORDER BY b.SourceRecordId DESC
            ) AS rn
        INTO #SrcUser
        FROM bronze.SourceRecord AS b
        CROSS APPLY OPENJSON(CAST(b.RawPayloadJson AS NVARCHAR(MAX)))
            WITH
            (
                UserId      NVARCHAR(64)  N'$.id',
                UserName    NVARCHAR(MAX) N'$.name',
                Gender      NVARCHAR(50)  N'$.gender',
                SchoolName  NVARCHAR(MAX) N'$.school',
                YearOfBirth NVARCHAR(50)  N'$.year_of_birth'
            ) AS j
        WHERE b.BatchId = @BatchId AND b.SourceName = N'user_profiles.jsonl';

        INSERT INTO silver.UserProfile
            (BatchId, UserId, SourceRecordId, UserName, Gender, SchoolName, YearOfBirth)
        SELECT
            @BatchId, UserId, SourceRecordId,
            LEFT(UserName, 256), Gender, LEFT(SchoolName, 512), YearOfBirth
        FROM #SrcUser
        WHERE rn = 1
          AND UserId IS NOT NULL
          AND UserName IS NOT NULL
          AND PATINDEX(N'%[A-Za-z0-9' + NCHAR(0x4E00) + N'-' + NCHAR(0x9FFF) + N']%' COLLATE Latin1_General_BIN2, UserName) > 0;
        SET @n = @@ROWCOUNT;

        INSERT INTO dq.RejectRecord
            (BatchId, LayerName, SourceName, SourceRecordId, RejectCode, RejectReason)
        SELECT
            @BatchId, N'Silver', N'user_profiles.jsonl', SourceRecordId,
            CASE
                WHEN UserId IS NULL   THEN N'MISSING_USER_ID'
                WHEN UserName IS NULL THEN N'MISSING_USER_NAME'
                ELSE N'INVALID_USER_NAME'
            END,
            CASE
                WHEN UserId IS NULL   THEN N'Thiếu mã người dùng (UserId NULL/rỗng).'
                WHEN UserName IS NULL THEN CONCAT(N'Thiếu tên người dùng (UserName NULL/rỗng) cho UserId = ', UserId)
                ELSE CONCAT(N'Tên người dùng chỉ chứa emoji/ký tự đặc biệt cho UserId = ', UserId)
            END
        FROM #SrcUser
        WHERE UserId IS NULL
           OR (rn = 1 AND (
                UserName IS NULL
                OR PATINDEX(N'%[A-Za-z0-9' + NCHAR(0x4E00) + N'-' + NCHAR(0x9FFF) + N']%' COLLATE Latin1_General_BIN2, UserName) = 0
              ));
        SET @rej = @@ROWCOUNT;

        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.UserProfile', N'user_profiles.jsonl',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'user_profiles.jsonl'), @n, @rej);
        DROP TABLE #SrcUser;

        -- 2.2 Course (course.json)
        DROP TABLE IF EXISTS #SrcCourse;
        SELECT
            b.SourceRecordId,
            NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.CourseId, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'')   AS CourseId,
            NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.CourseName, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'') AS CourseName,
            CASE WHEN LOWER(LTRIM(RTRIM(ISNULL(j.Prerequisites, N'')))) IN (N'', N'null', N'none', N'n/a', N'nan') THEN NULL ELSE LTRIM(RTRIM(j.Prerequisites)) END AS Prerequisites,
            CASE WHEN LOWER(LTRIM(RTRIM(ISNULL(j.About, N''))))         IN (N'', N'null', N'none', N'n/a', N'nan') THEN NULL ELSE j.About END AS About,
            ROW_NUMBER() OVER (
                PARTITION BY NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.CourseId, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'')
                ORDER BY b.SourceRecordId DESC
            ) AS rn
        INTO #SrcCourse
        FROM bronze.SourceRecord AS b
        CROSS APPLY OPENJSON(CAST(b.RawPayloadJson AS NVARCHAR(MAX)))
            WITH
            (
                CourseId      NVARCHAR(64)  N'$.id',
                CourseName    NVARCHAR(MAX) N'$.name',
                Prerequisites NVARCHAR(MAX) N'$.prerequisites',
                About         NVARCHAR(MAX) N'$.about'
            ) AS j
        WHERE b.BatchId = @BatchId AND b.SourceName = N'course.json';

        INSERT INTO silver.Course
            (BatchId, CourseId, SourceRecordId, CourseName, Prerequisites, About)
        SELECT
            @BatchId, CourseId, SourceRecordId,
            LEFT(CourseName, 512), Prerequisites, About
        FROM #SrcCourse
        WHERE rn = 1
          AND CourseId IS NOT NULL
          AND CourseName IS NOT NULL
          AND PATINDEX(N'%[A-Za-z0-9' + NCHAR(0x4E00) + N'-' + NCHAR(0x9FFF) + N']%' COLLATE Latin1_General_BIN2, CourseName) > 0;
        SET @n = @@ROWCOUNT;

        INSERT INTO dq.RejectRecord
            (BatchId, LayerName, SourceName, SourceRecordId, RejectCode, RejectReason)
        SELECT
            @BatchId, N'Silver', N'course.json', SourceRecordId,
            CASE
                WHEN CourseId IS NULL   THEN N'MISSING_COURSE_ID'
                WHEN CourseName IS NULL THEN N'MISSING_COURSE_NAME'
                ELSE N'INVALID_COURSE_NAME'
            END,
            CASE
                WHEN CourseId IS NULL   THEN N'Thiếu mã khóa học (CourseId NULL/rỗng).'
                WHEN CourseName IS NULL THEN CONCAT(N'Thiếu tên khóa học (CourseName NULL/rỗng) cho CourseId = ', CourseId)
                ELSE CONCAT(N'Tên khóa học không có ký tự chữ/số hợp lệ cho CourseId = ', CourseId)
            END
        FROM #SrcCourse
        WHERE CourseId IS NULL
           OR (rn = 1 AND (
                CourseName IS NULL
                OR PATINDEX(N'%[A-Za-z0-9' + NCHAR(0x4E00) + N'-' + NCHAR(0x9FFF) + N']%' COLLATE Latin1_General_BIN2, CourseName) = 0
              ));
        SET @rej = @@ROWCOUNT;

        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.Course', N'course.json',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'course.json'), @n, @rej);
        DROP TABLE #SrcCourse;

        -- 2.3 Teacher (teacher.json)
        DROP TABLE IF EXISTS #SrcTeacher;
        SELECT
            b.SourceRecordId,
            NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.TeacherId, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'')   AS TeacherId,
            NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.TeacherName, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'') AS TeacherName,
            CASE WHEN LOWER(LTRIM(RTRIM(ISNULL(j.NameEnglish, N''))))      IN (N'', N'null', N'none', N'n/a', N'nan') THEN NULL ELSE LTRIM(RTRIM(j.NameEnglish)) END AS NameEnglish,
            CASE WHEN LOWER(LTRIM(RTRIM(ISNULL(j.JobTitle, N''))))         IN (N'', N'null', N'none', N'n/a', N'nan') THEN NULL ELSE LTRIM(RTRIM(j.JobTitle)) END AS JobTitle,
            CASE WHEN LOWER(LTRIM(RTRIM(ISNULL(j.OrganizationName, N'')))) IN (N'', N'null', N'none', N'n/a', N'nan') THEN NULL ELSE LTRIM(RTRIM(j.OrganizationName)) END AS OrganizationName,
            CASE WHEN LOWER(LTRIM(RTRIM(ISNULL(j.About, N''))))            IN (N'', N'null', N'none', N'n/a', N'nan') THEN NULL ELSE j.About END AS About,
            ROW_NUMBER() OVER (
                PARTITION BY NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.TeacherId, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'')
                ORDER BY b.SourceRecordId DESC
            ) AS rn
        INTO #SrcTeacher
        FROM bronze.SourceRecord AS b
        CROSS APPLY OPENJSON(CAST(b.RawPayloadJson AS NVARCHAR(MAX)))
            WITH
            (
                TeacherId        NVARCHAR(64)  N'$.id',
                TeacherName      NVARCHAR(MAX) N'$.name',
                NameEnglish      NVARCHAR(MAX) N'$.name_en',
                JobTitle         NVARCHAR(MAX) N'$.job_title',
                OrganizationName NVARCHAR(MAX) N'$.org_name',
                About            NVARCHAR(MAX) N'$.about'
            ) AS j
        WHERE b.BatchId = @BatchId AND b.SourceName = N'teacher.json';

        INSERT INTO silver.Teacher
            (BatchId, TeacherId, SourceRecordId, TeacherName, NameEnglish, JobTitle, OrganizationName, About)
        SELECT
            @BatchId, TeacherId, SourceRecordId,
            LEFT(TeacherName, 256), LEFT(NameEnglish, 256), LEFT(JobTitle, 512), LEFT(OrganizationName, 512), About
        FROM #SrcTeacher
        WHERE rn = 1
          AND TeacherId IS NOT NULL
          AND TeacherName IS NOT NULL
          AND PATINDEX(N'%[A-Za-z0-9' + NCHAR(0x4E00) + N'-' + NCHAR(0x9FFF) + N']%' COLLATE Latin1_General_BIN2, TeacherName) > 0;
        SET @n = @@ROWCOUNT;

        INSERT INTO dq.RejectRecord
            (BatchId, LayerName, SourceName, SourceRecordId, RejectCode, RejectReason)
        SELECT
            @BatchId, N'Silver', N'teacher.json', SourceRecordId,
            CASE
                WHEN TeacherId IS NULL   THEN N'MISSING_TEACHER_ID'
                WHEN TeacherName IS NULL THEN N'MISSING_TEACHER_NAME'
                ELSE N'INVALID_TEACHER_NAME'
            END,
            CASE
                WHEN TeacherId IS NULL   THEN N'Thiếu mã giảng viên (TeacherId NULL/rỗng).'
                WHEN TeacherName IS NULL THEN CONCAT(N'Thiếu tên giảng viên (TeacherName NULL/rỗng) cho TeacherId = ', TeacherId)
                ELSE CONCAT(N'Tên giảng viên không có ký tự chữ/số hợp lệ cho TeacherId = ', TeacherId)
            END
        FROM #SrcTeacher
        WHERE TeacherId IS NULL
           OR (rn = 1 AND (
                TeacherName IS NULL
                OR PATINDEX(N'%[A-Za-z0-9' + NCHAR(0x4E00) + N'-' + NCHAR(0x9FFF) + N']%' COLLATE Latin1_General_BIN2, TeacherName) = 0
              ));
        SET @rej = @@ROWCOUNT;

        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.Teacher', N'teacher.json',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'teacher.json'), @n, @rej);
        DROP TABLE #SrcTeacher;

        -- 2.4 School (school.json)
        DROP TABLE IF EXISTS #SrcSchool;
        SELECT
            b.SourceRecordId,
            NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.SchoolId, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'')   AS SchoolId,
            NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.SchoolName, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'') AS SchoolName,
            CASE WHEN LOWER(LTRIM(RTRIM(ISNULL(j.NameEnglish, N'')))) IN (N'', N'null', N'none', N'n/a', N'nan') THEN NULL ELSE LTRIM(RTRIM(j.NameEnglish)) END AS NameEnglish,
            CASE WHEN LOWER(LTRIM(RTRIM(ISNULL(j.Sign, N''))))        IN (N'', N'null', N'none', N'n/a', N'nan') THEN NULL ELSE LTRIM(RTRIM(j.Sign)) END AS Sign,
            CASE WHEN LOWER(LTRIM(RTRIM(ISNULL(j.Motto, N''))))       IN (N'', N'null', N'none', N'n/a', N'nan') THEN NULL ELSE LTRIM(RTRIM(j.Motto)) END AS Motto,
            CASE WHEN LOWER(LTRIM(RTRIM(ISNULL(j.About, N''))))       IN (N'', N'null', N'none', N'n/a', N'nan') THEN NULL ELSE j.About END AS About,
            ROW_NUMBER() OVER (
                PARTITION BY NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(j.SchoolId, CHAR(13), N' '), CHAR(10), N' '), CHAR(9), N' '))), N'')
                ORDER BY b.SourceRecordId DESC
            ) AS rn
        INTO #SrcSchool
        FROM bronze.SourceRecord AS b
        CROSS APPLY OPENJSON(CAST(b.RawPayloadJson AS NVARCHAR(MAX)))
            WITH
            (
                SchoolId    NVARCHAR(64)  N'$.id',
                SchoolName  NVARCHAR(MAX) N'$.name',
                NameEnglish NVARCHAR(MAX) N'$.name_en',
                Sign        NVARCHAR(MAX) N'$.sign',
                Motto       NVARCHAR(MAX) N'$.motto',
                About       NVARCHAR(MAX) N'$.about'
            ) AS j
        WHERE b.BatchId = @BatchId AND b.SourceName = N'school.json';

        INSERT INTO silver.School
            (BatchId, SchoolId, SourceRecordId, SchoolName, NameEnglish, Sign, Motto, About)
        SELECT
            @BatchId, SchoolId, SourceRecordId,
            LEFT(SchoolName, 512), LEFT(NameEnglish, 512), LEFT(Sign, 128), LEFT(Motto, 512), About
        FROM #SrcSchool
        WHERE rn = 1
          AND SchoolId IS NOT NULL
          AND SchoolName IS NOT NULL
          AND PATINDEX(N'%[A-Za-z0-9' + NCHAR(0x4E00) + N'-' + NCHAR(0x9FFF) + N']%' COLLATE Latin1_General_BIN2, SchoolName) > 0;
        SET @n = @@ROWCOUNT;

        INSERT INTO dq.RejectRecord
            (BatchId, LayerName, SourceName, SourceRecordId, RejectCode, RejectReason)
        SELECT
            @BatchId, N'Silver', N'school.json', SourceRecordId,
            CASE
                WHEN SchoolId IS NULL   THEN N'MISSING_SCHOOL_ID'
                WHEN SchoolName IS NULL THEN N'MISSING_SCHOOL_NAME'
                ELSE N'INVALID_SCHOOL_NAME'
            END,
            CASE
                WHEN SchoolId IS NULL   THEN N'Thiếu mã trường (SchoolId NULL/rỗng).'
                WHEN SchoolName IS NULL THEN CONCAT(N'Thiếu tên trường (SchoolName NULL/rỗng) cho SchoolId = ', SchoolId)
                ELSE CONCAT(N'Tên trường không có ký tự chữ/số hợp lệ cho SchoolId = ', SchoolId)
            END
        FROM #SrcSchool
        WHERE SchoolId IS NULL
           OR (rn = 1 AND (
                SchoolName IS NULL
                OR PATINDEX(N'%[A-Za-z0-9' + NCHAR(0x4E00) + N'-' + NCHAR(0x9FFF) + N']%' COLLATE Latin1_General_BIN2, SchoolName) = 0
              ));
        SET @rej = @@ROWCOUNT;

        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.School', N'school.json',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'school.json'), @n, @rej);
        DROP TABLE #SrcSchool;

        -- ====================================================================
        -- 3. REFERENCE: bảng con có mảng lồng (cần Course đã có trong cùng batch)
        -- ====================================================================

        -- 3.1 CourseField (course-field.json)
        ;WITH Src AS
        (
            SELECT
                b.SourceRecordId,
                CASE WHEN LTRIM(RTRIM(j.CourseRaw)) LIKE N'C[_]%' THEN LTRIM(RTRIM(j.CourseRaw))
                     ELSE CONCAT(N'C_', LTRIM(RTRIM(j.CourseRaw))) END AS CourseId,
                LEFT(LTRIM(RTRIM(REPLACE(REPLACE(f.[value], CHAR(13), N' '), CHAR(10), N' '))), 256) AS FieldName
            FROM bronze.SourceRecord AS b
            CROSS APPLY OPENJSON(CAST(b.RawPayloadJson AS NVARCHAR(MAX)))
                WITH (CourseRaw NVARCHAR(60) N'$.course_id') AS j
            CROSS APPLY OPENJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.field')) AS f
            WHERE b.BatchId = @BatchId AND b.SourceName = N'course-field.json'
              AND j.CourseRaw IS NOT NULL
              AND ISJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.field')) = 1
              AND f.[value] IS NOT NULL
        ),
        Dedup AS
        (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY CourseId, FieldName ORDER BY SourceRecordId DESC) AS rn
            FROM Src
            WHERE FieldName <> N''
        )
        INSERT INTO silver.CourseField (BatchId, CourseId, FieldName, SourceRecordId)
        SELECT @BatchId, d.CourseId, d.FieldName, d.SourceRecordId
        FROM Dedup AS d
        WHERE d.rn = 1
          AND EXISTS (SELECT 1 FROM silver.Course AS c WHERE c.BatchId = @BatchId AND c.CourseId = d.CourseId);
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.CourseField', N'course-field.json',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'course-field.json'), @n, 0);

        -- 3.2 CourseResource (course.json)
        INSERT INTO silver.CourseResource
            (BatchId, CourseId, ResourceOrdinal, SourceRecordId, ResourceId, ResourceType, Chapter)
        SELECT
            @BatchId,
            c.CourseId,
            CAST(r.[key] AS INT) + 1,
            c.SourceRecordId,
            LTRIM(RTRIM(rr.ResourceId)),
            CASE WHEN LTRIM(RTRIM(rr.ResourceId)) LIKE N'V[_]%'  THEN N'video'
                 WHEN LTRIM(RTRIM(rr.ResourceId)) LIKE N'Ex[_]%' THEN N'exercise'
                 ELSE N'unknown' END,
            NULLIF(LTRIM(RTRIM(rr.Chapter)), N'')
        FROM silver.Course AS c
        INNER JOIN bronze.SourceRecord AS b ON b.SourceRecordId = c.SourceRecordId
        CROSS APPLY OPENJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.resource')) AS r
        CROSS APPLY OPENJSON(r.[value])
            WITH (ResourceId NVARCHAR(64) N'$.resource_id', Chapter NVARCHAR(64) N'$.chapter') AS rr
        WHERE c.BatchId = @BatchId
          AND ISJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.resource')) = 1
          AND ISJSON(r.[value]) = 1
          AND NULLIF(LTRIM(RTRIM(rr.ResourceId)), N'') IS NOT NULL;
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.CourseResource', N'course.json',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'course.json'), @n, 0);

        -- 3.3 CourseResourceTitle (course.json)
        INSERT INTO silver.CourseResourceTitle
            (BatchId, CourseId, ResourceOrdinal, TitleOrdinal, TitleText)
        SELECT
            @BatchId,
            c.CourseId,
            CAST(r.[key] AS INT) + 1,
            CAST(t.[key] AS INT) + 1,
            LEFT(NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(t.[value], CHAR(13), N' '), CHAR(10), N' '))), N''), 1000)
        FROM silver.Course AS c
        INNER JOIN bronze.SourceRecord AS b ON b.SourceRecordId = c.SourceRecordId
        CROSS APPLY OPENJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.resource')) AS r
        CROSS APPLY OPENJSON(JSON_QUERY(r.[value], N'$.titles')) AS t
        WHERE c.BatchId = @BatchId
          AND ISJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.resource')) = 1
          AND ISJSON(r.[value]) = 1
          AND ISJSON(JSON_QUERY(r.[value], N'$.titles')) = 1
          AND NULLIF(LTRIM(RTRIM(JSON_VALUE(r.[value], N'$.resource_id'))), N'') IS NOT NULL;
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.CourseResourceTitle', N'course.json',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'course.json'), @n, 0);

        -- ====================================================================
        -- 4. REFERENCE: file .txt (hai cột ngăn cách bằng TAB, loại bỏ CR nếu có)
        -- ====================================================================

        -- 4.1 CourseTeacher (course-teacher.txt)
        ;WITH Src AS
        (
            SELECT
                b.SourceRecordId,
                LTRIM(RTRIM(REPLACE(LEFT(b.RawPayloadText, tp.TabPos - 1), CHAR(13), N''))) AS CourseId,
                LTRIM(RTRIM(REPLACE(SUBSTRING(b.RawPayloadText, tp.TabPos + 1, 4000), CHAR(13), N''))) AS TeacherId
            FROM bronze.SourceRecord AS b
            CROSS APPLY (SELECT NULLIF(CHARINDEX(CHAR(9), b.RawPayloadText), 0) AS TabPos) AS tp
            WHERE b.BatchId = @BatchId AND b.SourceName = N'course-teacher.txt'
              AND b.RawPayloadText IS NOT NULL AND tp.TabPos IS NOT NULL
        ),
        Dedup AS
        (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY CourseId, TeacherId ORDER BY SourceRecordId DESC) AS rn
            FROM Src
        )
        INSERT INTO silver.CourseTeacher (BatchId, CourseId, TeacherId, SourceRecordId)
        SELECT @BatchId, d.CourseId, d.TeacherId, d.SourceRecordId
        FROM Dedup AS d
        WHERE d.rn = 1 AND d.CourseId <> N'' AND d.TeacherId <> N''
          AND EXISTS (SELECT 1 FROM silver.Course  AS c WHERE c.BatchId = @BatchId AND c.CourseId  = d.CourseId)
          AND EXISTS (SELECT 1 FROM silver.Teacher AS t WHERE t.BatchId = @BatchId AND t.TeacherId = d.TeacherId);
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.CourseTeacher', N'course-teacher.txt',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'course-teacher.txt'), @n, 0);

        -- 4.2 CourseSchool (course-school.txt)
        ;WITH Src AS
        (
            SELECT
                b.SourceRecordId,
                LTRIM(RTRIM(REPLACE(LEFT(b.RawPayloadText, tp.TabPos - 1), CHAR(13), N''))) AS CourseId,
                LTRIM(RTRIM(REPLACE(SUBSTRING(b.RawPayloadText, tp.TabPos + 1, 4000), CHAR(13), N''))) AS SchoolId
            FROM bronze.SourceRecord AS b
            CROSS APPLY (SELECT NULLIF(CHARINDEX(CHAR(9), b.RawPayloadText), 0) AS TabPos) AS tp
            WHERE b.BatchId = @BatchId AND b.SourceName = N'course-school.txt'
              AND b.RawPayloadText IS NOT NULL AND tp.TabPos IS NOT NULL
        ),
        Dedup AS
        (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY CourseId, SchoolId ORDER BY SourceRecordId DESC) AS rn
            FROM Src
        )
        INSERT INTO silver.CourseSchool (BatchId, CourseId, SchoolId, SourceRecordId)
        SELECT @BatchId, d.CourseId, d.SchoolId, d.SourceRecordId
        FROM Dedup AS d
        WHERE d.rn = 1 AND d.CourseId <> N'' AND d.SchoolId <> N''
          AND EXISTS (SELECT 1 FROM silver.Course AS c WHERE c.BatchId = @BatchId AND c.CourseId = d.CourseId)
          AND EXISTS (SELECT 1 FROM silver.School AS s WHERE s.BatchId = @BatchId AND s.SchoolId = d.SchoolId);
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.CourseSchool', N'course-school.txt',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'course-school.txt'), @n, 0);

        -- 4.3 ExerciseProblem (exercise-problem.txt)
        ;WITH Src AS
        (
            SELECT
                b.SourceRecordId,
                LTRIM(RTRIM(REPLACE(LEFT(b.RawPayloadText, tp.TabPos - 1), CHAR(13), N''))) AS ExerciseId,
                LTRIM(RTRIM(REPLACE(SUBSTRING(b.RawPayloadText, tp.TabPos + 1, 4000), CHAR(13), N''))) AS ProblemId
            FROM bronze.SourceRecord AS b
            CROSS APPLY (SELECT NULLIF(CHARINDEX(CHAR(9), b.RawPayloadText), 0) AS TabPos) AS tp
            WHERE b.BatchId = @BatchId AND b.SourceName = N'exercise-problem.txt'
              AND b.RawPayloadText IS NOT NULL AND tp.TabPos IS NOT NULL
        ),
        Dedup AS
        (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY ExerciseId, ProblemId ORDER BY SourceRecordId DESC) AS rn
            FROM Src
        )
        INSERT INTO silver.ExerciseProblem (BatchId, ExerciseId, ProblemId, SourceRecordId)
        SELECT @BatchId, ExerciseId, ProblemId, SourceRecordId
        FROM Dedup
        WHERE rn = 1 AND ExerciseId <> N'' AND ProblemId <> N'';
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.ExerciseProblem', N'exercise-problem.txt',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'exercise-problem.txt'), @n, 0);

        -- 4.4 VideoIdCcid (video_id-ccid.txt)
        ;WITH Src AS
        (
            SELECT
                b.SourceRecordId,
                LTRIM(RTRIM(REPLACE(LEFT(b.RawPayloadText, tp.TabPos - 1), CHAR(13), N''))) AS VideoId,
                LTRIM(RTRIM(REPLACE(SUBSTRING(b.RawPayloadText, tp.TabPos + 1, 4000), CHAR(13), N''))) AS Ccid
            FROM bronze.SourceRecord AS b
            CROSS APPLY (SELECT NULLIF(CHARINDEX(CHAR(9), b.RawPayloadText), 0) AS TabPos) AS tp
            WHERE b.BatchId = @BatchId AND b.SourceName = N'video_id-ccid.txt'
              AND b.RawPayloadText IS NOT NULL AND tp.TabPos IS NOT NULL
        ),
        Dedup AS
        (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY VideoId, Ccid ORDER BY SourceRecordId DESC) AS rn
            FROM Src
        )
        INSERT INTO silver.VideoIdCcid (BatchId, VideoId, Ccid, SourceRecordId)
        SELECT @BatchId, VideoId, Ccid, SourceRecordId
        FROM Dedup
        WHERE rn = 1 AND VideoId <> N'' AND Ccid <> N'';
        SET @n = @@ROWCOUNT;
        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.VideoIdCcid', N'video_id-ccid.txt',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'video_id-ccid.txt'), @n, 0);

        -- ====================================================================
        -- 5. EVENT: Chuẩn hóa & Full DQ -> đẩy lỗi vào dq.RejectRecord
        -- ====================================================================

        -- 5.1 Enrollment (user.json)
        DROP TABLE IF EXISTS #SrcEnroll;
        SELECT
            b.SourceRecordId,
            CAST(c.[key] AS INT) + 1 AS EventOrdinal,
            NULLIF(LTRIM(RTRIM(CAST(JSON_VALUE(b.RawPayloadJson, N'$.id') AS NVARCHAR(64)))), N'') AS UserId,
            CASE
                WHEN TRY_CONVERT(BIGINT, c.[value]) IS NOT NULL
                THEN CONCAT(N'C_', CONVERT(NVARCHAR(30), TRY_CONVERT(BIGINT, c.[value])))
                ELSE NULL
            END AS CourseId,
            TRY_CONVERT(DATETIME2(0), t.[value], 120) AS EnrollmentAt
        INTO #SrcEnroll
        FROM bronze.SourceRecord AS b
        CROSS APPLY OPENJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.course_order')) AS c
        CROSS APPLY OPENJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.enroll_time'))  AS t
        WHERE b.BatchId = @BatchId AND b.SourceName = N'user.json'
          AND ISJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.course_order')) = 1
          AND ISJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.enroll_time')) = 1
          AND c.[key] = t.[key];

        INSERT INTO silver.Enrollment
            (BatchId, SourceRecordId, EventOrdinal, UserId, CourseId, EnrollmentAt)
        SELECT
            @BatchId, SourceRecordId, EventOrdinal, UserId, CourseId, EnrollmentAt
        FROM #SrcEnroll
        WHERE UserId IS NOT NULL
          AND CourseId IS NOT NULL
          AND EnrollmentAt IS NOT NULL
          AND EnrollmentAt >= @MinValidTime
          AND EnrollmentAt <= @MaxValidTime;
        SET @n = @@ROWCOUNT;

        INSERT INTO dq.RejectRecord
            (BatchId, LayerName, SourceName, SourceRecordId, EventOrdinal, RejectCode, RejectReason)
        SELECT
            @BatchId, N'Silver', N'user.json', SourceRecordId, EventOrdinal,
            CASE
                WHEN UserId IS NULL OR CourseId IS NULL THEN N'MISSING_ENROLL_KEY'
                ELSE N'INVALID_ENROLL_TIME'
            END,
            CASE
                WHEN UserId IS NULL OR CourseId IS NULL
                THEN N'Thiếu UserId hoặc CourseId không hợp lệ trong sự kiện đăng ký.'
                ELSE CONCAT(N'Thời gian đăng ký (EnrollmentAt) NULL hoặc ngoài khoảng hợp lệ cho UserId = ', UserId)
            END
        FROM #SrcEnroll
        WHERE UserId IS NULL
           OR CourseId IS NULL
           OR EnrollmentAt IS NULL
           OR EnrollmentAt < @MinValidTime
           OR EnrollmentAt > @MaxValidTime;
        SET @rej = @@ROWCOUNT;

        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.Enrollment', N'user.json',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'user.json'), @n, @rej);
        DROP TABLE #SrcEnroll;

        -- 5.2 ProblemSubmission (user-problem_part.json)
        DROP TABLE IF EXISTS #SrcSub;
        SELECT
            b.SourceRecordId,
            NULLIF(LTRIM(RTRIM(CAST(JSON_VALUE(b.RawPayloadJson, N'$.log_id')     AS NVARCHAR(64)))), N'') AS LogId,
            NULLIF(LTRIM(RTRIM(CAST(JSON_VALUE(b.RawPayloadJson, N'$.problem_id') AS NVARCHAR(64)))), N'') AS ProblemId,
            NULLIF(LTRIM(RTRIM(CAST(JSON_VALUE(b.RawPayloadJson, N'$.user_id')    AS NVARCHAR(64)))), N'') AS UserId,
            ISNULL(TRY_CAST(JSON_VALUE(b.RawPayloadJson, N'$.is_correct') AS BIT), 0) AS IsCorrect,
            TRY_CAST(JSON_VALUE(b.RawPayloadJson, N'$.attempts') AS INT)              AS RawAttempts,
            ISNULL(TRY_CAST(JSON_VALUE(b.RawPayloadJson, N'$.attempts') AS INT), 1)   AS Attempts,
            TRY_CAST(JSON_VALUE(b.RawPayloadJson, N'$.score') AS DECIMAL(18,6))       AS RawScore,
            CASE
                WHEN ISNULL(TRY_CAST(JSON_VALUE(b.RawPayloadJson, N'$.is_correct') AS BIT), 0) = 1
                     AND (TRY_CAST(JSON_VALUE(b.RawPayloadJson, N'$.score') AS DECIMAL(18,6)) IS NULL
                          OR TRY_CAST(JSON_VALUE(b.RawPayloadJson, N'$.score') AS DECIMAL(18,6)) <= 0)
                    THEN CAST(1.0 AS DECIMAL(18,6))
                WHEN ISNULL(TRY_CAST(JSON_VALUE(b.RawPayloadJson, N'$.is_correct') AS BIT), 0) = 0
                     AND (TRY_CAST(JSON_VALUE(b.RawPayloadJson, N'$.score') AS DECIMAL(18,6)) IS NULL
                          OR TRY_CAST(JSON_VALUE(b.RawPayloadJson, N'$.score') AS DECIMAL(18,6)) < 0)
                    THEN CAST(0.0 AS DECIMAL(18,6))
                ELSE TRY_CAST(JSON_VALUE(b.RawPayloadJson, N'$.score') AS DECIMAL(18,6))
            END AS CleanedScore,
            TRY_CONVERT(DATETIME2(0), JSON_VALUE(b.RawPayloadJson, N'$.submit_time'), 120) AS SubmitTime
        INTO #SrcSub
        FROM bronze.SourceRecord AS b
        WHERE b.BatchId = @BatchId AND b.SourceName = N'user-problem_part.json';

        ;WITH ValidSub AS
        (
            SELECT
                SourceRecordId, LogId, ProblemId, UserId, IsCorrect, Attempts, CleanedScore, SubmitTime
            FROM #SrcSub
            WHERE LogId IS NOT NULL
              AND ProblemId IS NOT NULL
              AND UserId IS NOT NULL
              AND (RawAttempts IS NULL OR RawAttempts > 0)
              AND CleanedScore IS NOT NULL AND CleanedScore >= 0
              AND SubmitTime IS NOT NULL
              AND SubmitTime >= @MinValidTime
              AND SubmitTime <= @MaxValidTime
        ),
        Normalized AS
        (
            SELECT
                SourceRecordId, LogId, ProblemId, UserId, IsCorrect, Attempts, SubmitTime,
                CASE
                    WHEN MAX(CleanedScore) OVER (PARTITION BY ProblemId) > 0
                        THEN CAST((CleanedScore * 10.0) / MAX(CleanedScore) OVER (PARTITION BY ProblemId) AS DECIMAL(18,6))
                    ELSE CAST(0.0 AS DECIMAL(18,6))
                END AS Score10
            FROM ValidSub
        )
        INSERT INTO silver.ProblemSubmission
            (BatchId, SourceRecordId, LogId, ProblemId, UserId, IsCorrect, Attempts, Score, SubmitTime)
        SELECT
            @BatchId, SourceRecordId, LogId, ProblemId, UserId, IsCorrect, Attempts, Score10, SubmitTime
        FROM Normalized;
        SET @n = @@ROWCOUNT;

        INSERT INTO dq.RejectRecord
            (BatchId, LayerName, SourceName, SourceRecordId, RejectCode, RejectReason)
        SELECT
            @BatchId, N'Silver', N'user-problem_part.json', SourceRecordId,
            CASE
                WHEN LogId IS NULL OR ProblemId IS NULL OR UserId IS NULL THEN N'MISSING_SUBMISSION_KEY'
                WHEN RawAttempts IS NOT NULL AND RawAttempts <= 0         THEN N'INVALID_ATTEMPTS'
                WHEN CleanedScore IS NULL OR CleanedScore < 0             THEN N'INVALID_SCORE'
                ELSE N'INVALID_SUBMISSION_TIME'
            END,
            CASE
                WHEN LogId IS NULL OR ProblemId IS NULL OR UserId IS NULL THEN N'Thiếu LogId, ProblemId hoặc UserId trong lượt nộp bài.'
                WHEN RawAttempts IS NOT NULL AND RawAttempts <= 0         THEN CONCAT(N'Số lần thử (Attempts <= 0) không hợp lệ cho LogId = ', LogId)
                WHEN CleanedScore IS NULL OR CleanedScore < 0             THEN CONCAT(N'Điểm số không hợp lệ cho LogId = ', LogId)
                ELSE CONCAT(N'Thời gian nộp bài (SubmitTime) NULL hoặc ngoài khoảng hợp lệ cho LogId = ', LogId)
            END
        FROM #SrcSub
        WHERE LogId IS NULL
           OR ProblemId IS NULL
           OR UserId IS NULL
           OR (RawAttempts IS NOT NULL AND RawAttempts <= 0)
           OR CleanedScore IS NULL OR CleanedScore < 0
           OR SubmitTime IS NULL
           OR SubmitTime < @MinValidTime
           OR SubmitTime > @MaxValidTime;
        SET @rej = @@ROWCOUNT;

        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.ProblemSubmission', N'user-problem_part.json',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'user-problem_part.json'), @n, @rej);
        DROP TABLE #SrcSub;

        -- 5.3 VideoSegment (user-video_part.json)
        DROP TABLE IF EXISTS #SrcVideo;
        SELECT
            b.SourceRecordId,
            CAST(v.[key] AS INT) + 1 AS SequenceIndex,
            CAST(s.[key] AS INT) + 1 AS SegmentIndex,
            NULLIF(LTRIM(RTRIM(CAST(JSON_VALUE(b.RawPayloadJson, N'$.user_id') AS NVARCHAR(64)))), N'') AS UserId,
            NULLIF(LTRIM(RTRIM(CAST(JSON_VALUE(v.[value], N'$.video_id')       AS NVARCHAR(64)))), N'') AS VideoId,
            TRY_CONVERT(FLOAT, JSON_VALUE(s.[value], N'$.start_point'))      AS StartPoint,
            TRY_CONVERT(FLOAT, JSON_VALUE(s.[value], N'$.end_point'))        AS EndPoint,
            ISNULL(TRY_CONVERT(FLOAT, JSON_VALUE(s.[value], N'$.speed')), 1.0) AS Speed,
            TRY_CONVERT(FLOAT, JSON_VALUE(s.[value], N'$.local_start_time')) AS LocalStart,
            CASE
                WHEN TRY_CONVERT(FLOAT, JSON_VALUE(s.[value], N'$.local_start_time')) BETWEEN 0 AND 2147483647
                THEN CAST(TRY_CONVERT(FLOAT, JSON_VALUE(s.[value], N'$.local_start_time')) AS BIGINT)
            END AS LocalStartTime,
            CASE
                WHEN TRY_CONVERT(FLOAT, JSON_VALUE(s.[value], N'$.local_start_time')) BETWEEN 0 AND 2147483647
                THEN DATEADD(SECOND, CAST(TRY_CONVERT(FLOAT, JSON_VALUE(s.[value], N'$.local_start_time')) AS INT), CAST('1970-01-01' AS DATETIME2(0)))
            END AS EventTimeUtc
        INTO #SrcVideo
        FROM bronze.SourceRecord AS b
        CROSS APPLY OPENJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.seq')) AS v
        CROSS APPLY OPENJSON(JSON_QUERY(v.[value], N'$.segment')) AS s
        WHERE b.BatchId = @BatchId AND b.SourceName = N'user-video_part.json'
          AND ISJSON(JSON_QUERY(CAST(b.RawPayloadJson AS NVARCHAR(MAX)), N'$.seq')) = 1
          AND ISJSON(v.[value]) = 1
          AND ISJSON(JSON_QUERY(v.[value], N'$.segment')) = 1;

        INSERT INTO silver.VideoSegment
            (BatchId, SourceRecordId, SequenceIndex, SegmentIndex, UserId, VideoId,
             StartPoint, EndPoint, Speed, LocalStartTime, EventTimeUtc)
        SELECT
            @BatchId, SourceRecordId, SequenceIndex, SegmentIndex, UserId, VideoId,
            StartPoint, EndPoint, Speed, LocalStartTime, EventTimeUtc
        FROM #SrcVideo
        WHERE UserId IS NOT NULL
          AND VideoId IS NOT NULL
          AND StartPoint IS NOT NULL AND EndPoint IS NOT NULL
          AND StartPoint >= 0 AND EndPoint > StartPoint
          AND (EndPoint - StartPoint) <= 14400
          AND Speed > 0 AND Speed <= 4.0
          AND EventTimeUtc IS NOT NULL
          AND EventTimeUtc >= @MinValidTime
          AND EventTimeUtc <= @MaxValidTime;
        SET @n = @@ROWCOUNT;

        INSERT INTO dq.RejectRecord
            (BatchId, LayerName, SourceName, SourceRecordId, EventOrdinal, RejectCode, RejectReason)
        SELECT
            @BatchId, N'Silver', N'user-video_part.json', SourceRecordId,
            SequenceIndex * 1000 + SegmentIndex,
            CASE
                WHEN UserId IS NULL OR VideoId IS NULL                          THEN N'MISSING_VIDEO_KEY'
                WHEN StartPoint IS NULL OR EndPoint IS NULL
                     OR StartPoint < 0 OR EndPoint <= StartPoint                THEN N'INVALID_VIDEO_INTERVAL'
                WHEN (EndPoint - StartPoint) > 14400                            THEN N'OUTLIER_VIDEO_DURATION'
                WHEN Speed <= 0 OR Speed > 4.0                                  THEN N'INVALID_VIDEO_SPEED'
                ELSE N'INVALID_VIDEO_TIME'
            END,
            CASE
                WHEN UserId IS NULL OR VideoId IS NULL                          THEN N'Thiếu UserId hoặc VideoId trong đoạn xem video.'
                WHEN StartPoint IS NULL OR EndPoint IS NULL
                     OR StartPoint < 0 OR EndPoint <= StartPoint                THEN CONCAT(N'Khoảng thời gian xem không hợp lệ (Start=', StartPoint, N', End=', EndPoint, N').')
                WHEN (EndPoint - StartPoint) > 14400                            THEN CONCAT(N'Thời lượng 1 đoạn xem bất thường (> 4 tiếng): ', CAST(EndPoint - StartPoint AS NVARCHAR(32)), N' giây.')
                WHEN Speed <= 0 OR Speed > 4.0                                  THEN CONCAT(N'Tốc độ phát bất thường (Speed = ', Speed, N').')
                ELSE CONCAT(N'Mốc thời gian xem video ngoài khoảng hợp lệ (2015 - hiện tại) cho UserId = ', UserId)
            END
        FROM #SrcVideo
        WHERE UserId IS NULL
           OR VideoId IS NULL
           OR StartPoint IS NULL OR EndPoint IS NULL
           OR StartPoint < 0 OR EndPoint <= StartPoint
           OR (EndPoint - StartPoint) > 14400
           OR Speed <= 0 OR Speed > 4.0
           OR EventTimeUtc IS NULL
           OR EventTimeUtc < @MinValidTime
           OR EventTimeUtc > @MaxValidTime;
        SET @rej = @@ROWCOUNT;

        INSERT INTO @Summary (TableName, SourceName, BronzeRecords, SilverRows, RejectedRows)
        VALUES (N'silver.VideoSegment', N'user-video_part.json',
            (SELECT COUNT_BIG(*) FROM bronze.SourceRecord WHERE BatchId = @BatchId AND SourceName = N'user-video_part.json'), @n, @rej);
        DROP TABLE #SrcVideo;

        COMMIT TRAN;

        SELECT @BatchId AS BatchId, TableName, SourceName, BronzeRecords, SilverRows, RejectedRows
        FROM @Summary
        WHERE BronzeRecords > 0 OR SilverRows > 0 OR RejectedRows > 0
        ORDER BY TableName;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0
            ROLLBACK TRAN;
        THROW;
    END CATCH
END;
GO


/* =============================================================================
   CHẠY TOÀN BỘ LỊCH SỬ TỪ BRONZE -> SILVER
   (Chạy riêng từng khối: 1. Bronze -> Silver; 2. Dịch Python; 3. Silver -> Gold)
   ============================================================================= */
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

