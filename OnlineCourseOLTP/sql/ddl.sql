-- ============================================================================
-- DDL CƠ SỞ DỮ LIỆU GIAO DỊCH: OnlineCourseOLTP (CHUẨN 3NF - 12 BẢNG)
-- Hệ quản trị: Microsoft SQL Server
-- ============================================================================

IF DB_ID(N'OnlineCourseOLTP') IS NULL
BEGIN
    CREATE DATABASE OnlineCourseOLTP;
END
GO

USE OnlineCourseOLTP;
GO

-- ============================================================================
-- 0. XÓA BẢNG CŨ THEO THỨ TỰ KHÓA NGOẠI (CHỈ BỎ COMMENT KHI MUỐN TẠO LẠI TỪ ĐẦU)
-- ============================================================================

DROP TABLE IF EXISTS dbo.ProblemSubmissions;
DROP TABLE IF EXISTS dbo.Enrollments;
DROP TABLE IF EXISTS dbo.Problems;
DROP TABLE IF EXISTS dbo.CourseResources;
DROP TABLE IF EXISTS dbo.CourseFields;
DROP TABLE IF EXISTS dbo.CourseSchools;
DROP TABLE IF EXISTS dbo.CourseTeachers;
DROP TABLE IF EXISTS dbo.Courses;
DROP TABLE IF EXISTS dbo.Fields;
DROP TABLE IF EXISTS dbo.Schools;
DROP TABLE IF EXISTS dbo.Teachers;
DROP TABLE IF EXISTS dbo.Users;
GO


-- ============================================================================
-- 1. NHÓM BẢNG THỰC THỂ GỐC & DANH MỤC (5 BẢNG)
-- ============================================================================

-- 1.1. Học viên
CREATE TABLE dbo.Users (
    UserId      NVARCHAR(64)  NOT NULL,
    UserName    NVARCHAR(256) NOT NULL,
    Gender      SMALLINT      NULL,
    SchoolName  NVARCHAR(512) NULL,
    YearOfBirth SMALLINT      NULL,
    UpdatedAt   DATETIME2     NOT NULL CONSTRAINT DF_Users_UpdatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_Users PRIMARY KEY CLUSTERED (UserId),
    CONSTRAINT CK_Users_Gender CHECK (Gender IS NULL OR Gender IN (0, 1, 2))
);
GO

-- 1.2. Giảng viên
CREATE TABLE dbo.Teachers (
    TeacherId        NVARCHAR(64)  NOT NULL,
    TeacherName      NVARCHAR(256) NOT NULL,
    NameEnglish      NVARCHAR(256) NULL,
    JobTitle         NVARCHAR(512) NULL,
    OrganizationName NVARCHAR(512) NULL,
    About            NVARCHAR(MAX) NULL,
    UpdatedAt        DATETIME2     NOT NULL CONSTRAINT DF_Teachers_UpdatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_Teachers PRIMARY KEY CLUSTERED (TeacherId)
);
GO

-- 1.3. Trường đào tạo
CREATE TABLE dbo.Schools (
    SchoolId    NVARCHAR(64)  NOT NULL,
    SchoolName  NVARCHAR(256) NOT NULL,
    NameEnglish NVARCHAR(256) NULL,
    Sign        NVARCHAR(128) NULL,
    Motto       NVARCHAR(512) NULL,
    About       NVARCHAR(MAX) NULL,
    UpdatedAt   DATETIME2     NOT NULL CONSTRAINT DF_Schools_UpdatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_Schools PRIMARY KEY CLUSTERED (SchoolId)
);
GO

-- 1.4. Lĩnh vực đào tạo (Tách danh mục chuẩn 3NF)
CREATE TABLE dbo.Fields (
    FieldId   INT           IDENTITY(1,1) NOT NULL,
    FieldName NVARCHAR(256) NOT NULL,
    UpdatedAt DATETIME2     NOT NULL CONSTRAINT DF_Fields_UpdatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_Fields PRIMARY KEY CLUSTERED (FieldId),
    CONSTRAINT UQ_Fields_FieldName UNIQUE (FieldName)
);
GO

-- 1.5. Khóa học (Đã loại bỏ các thuộc tính đa trị/lặp lại)
CREATE TABLE dbo.Courses (
    CourseId      NVARCHAR(64)  NOT NULL,
    CourseName    NVARCHAR(512) NOT NULL,
    Prerequisites NVARCHAR(MAX) NULL,
    About         NVARCHAR(MAX) NULL,
    UpdatedAt     DATETIME2     NOT NULL CONSTRAINT DF_Courses_UpdatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_Courses PRIMARY KEY CLUSTERED (CourseId)
);
GO

-- ============================================================================
-- 2. NHÓM BẢNG TRUNG GIAN QUAN HỆ NHIỀU - NHIỀU (3 BẢNG)
-- ============================================================================

-- 2.1. Khóa học - Giảng viên (N-N)
CREATE TABLE dbo.CourseTeachers (
    CourseId  NVARCHAR(64) NOT NULL,
    TeacherId NVARCHAR(64) NOT NULL,
    CONSTRAINT PK_CourseTeachers PRIMARY KEY CLUSTERED (CourseId, TeacherId),
    CONSTRAINT FK_CourseTeachers_Courses  FOREIGN KEY (CourseId)  REFERENCES dbo.Courses(CourseId),
    CONSTRAINT FK_CourseTeachers_Teachers FOREIGN KEY (TeacherId) REFERENCES dbo.Teachers(TeacherId)
);
GO

-- 2.2. Khóa học - Trường đào tạo (N-N)
CREATE TABLE dbo.CourseSchools (
    CourseId NVARCHAR(64) NOT NULL,
    SchoolId NVARCHAR(64) NOT NULL,
    CONSTRAINT PK_CourseSchools PRIMARY KEY CLUSTERED (CourseId, SchoolId),
    CONSTRAINT FK_CourseSchools_Courses FOREIGN KEY (CourseId) REFERENCES dbo.Courses(CourseId),
    CONSTRAINT FK_CourseSchools_Schools FOREIGN KEY (SchoolId) REFERENCES dbo.Schools(SchoolId)
);
GO

-- 2.3. Khóa học - Lĩnh vực (N-N)
CREATE TABLE dbo.CourseFields (
    CourseId NVARCHAR(64) NOT NULL,
    FieldId  INT          NOT NULL,
    CONSTRAINT PK_CourseFields PRIMARY KEY CLUSTERED (CourseId, FieldId),
    CONSTRAINT FK_CourseFields_Courses FOREIGN KEY (CourseId) REFERENCES dbo.Courses(CourseId),
    CONSTRAINT FK_CourseFields_Fields  FOREIGN KEY (FieldId)  REFERENCES dbo.Fields(FieldId)
);
GO

-- ============================================================================
-- 3. NHÓM BẢNG HỌC LIỆU & BÀI TẬP (2 BẢNG)
-- ============================================================================

-- 3.1. Tài nguyên khóa học (Video bài giảng & Tập bài tập)
CREATE TABLE dbo.CourseResources (
    ResourceId   NVARCHAR(64)   NOT NULL,
    CourseId     NVARCHAR(64)   NOT NULL,
    ResourceType NVARCHAR(32)   NOT NULL,
    ResourceName NVARCHAR(1000) NOT NULL,
    Chapter      NVARCHAR(256)  NULL,
    UpdatedAt    DATETIME2      NOT NULL CONSTRAINT DF_CourseResources_UpdatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_CourseResources PRIMARY KEY CLUSTERED (ResourceId),
    CONSTRAINT FK_CourseResources_Courses FOREIGN KEY (CourseId) REFERENCES dbo.Courses(CourseId)
);
GO

-- 3.2. Câu hỏi bài tập (Loại bỏ phụ thuộc bắc cầu CourseId -> chuẩn 3NF)
CREATE TABLE dbo.Problems (
    ProblemId  NVARCHAR(64)  NOT NULL,
    ExerciseId NVARCHAR(64)  NOT NULL,
    Question   NVARCHAR(512) NULL,
    CorrectAns NVARCHAR(64)  NULL,
    UpdatedAt  DATETIME2     NOT NULL CONSTRAINT DF_Problems_UpdatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_Problems PRIMARY KEY CLUSTERED (ProblemId),
    CONSTRAINT FK_Problems_CourseResources FOREIGN KEY (ExerciseId) REFERENCES dbo.CourseResources(ResourceId)
);
GO

-- ============================================================================
-- 4. NHÓM BẢNG GIAO DỊCH HỌC TẬP (2 BẢNG)
-- ============================================================================

-- 4.1. Đăng ký khóa học
CREATE TABLE dbo.Enrollments (
    EnrollmentId BIGINT       IDENTITY(1,1) NOT NULL,
    UserId       NVARCHAR(64) NOT NULL,
    CourseId     NVARCHAR(64) NOT NULL,
    EnrollmentAt DATETIME2    NOT NULL CONSTRAINT DF_Enrollments_EnrollmentAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_Enrollments PRIMARY KEY CLUSTERED (EnrollmentId),
    CONSTRAINT UQ_Enrollments_User_Course UNIQUE (UserId, CourseId),
    CONSTRAINT FK_Enrollments_Users   FOREIGN KEY (UserId)   REFERENCES dbo.Users(UserId),
    CONSTRAINT FK_Enrollments_Courses FOREIGN KEY (CourseId) REFERENCES dbo.Courses(CourseId)
);
GO

-- 4.2. Lịch sử nộp bài tập
CREATE TABLE dbo.ProblemSubmissions (
    SubmissionId BIGINT        IDENTITY(1,1) NOT NULL,
    UserId       NVARCHAR(64)  NOT NULL,
    ProblemId    NVARCHAR(64)  NOT NULL,
    IsCorrect    BIT           NOT NULL,
    Attempts     INT           NOT NULL CONSTRAINT DF_ProblemSubmissions_Attempts DEFAULT 1,
    Score        DECIMAL(10,2) NULL,
    SubmitTime   DATETIME2     NOT NULL CONSTRAINT DF_ProblemSubmissions_SubmitTime DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_ProblemSubmissions PRIMARY KEY CLUSTERED (SubmissionId),
    CONSTRAINT CK_ProblemSubmissions_Attempts CHECK (Attempts >= 1),
    CONSTRAINT FK_ProblemSubmissions_Users    FOREIGN KEY (UserId)    REFERENCES dbo.Users(UserId),
    CONSTRAINT FK_ProblemSubmissions_Problems FOREIGN KEY (ProblemId) REFERENCES dbo.Problems(ProblemId)
);
GO

-- ============================================================================
-- 5. CHỈ MỤC (INDEXES) PHỤC VỤ WEB & TRÍCH XUẤT CDC (extract.py)
-- ============================================================================

-- Tối ưu lọc thay đổi theo mốc thời gian UpdatedAt cho extract.py
CREATE NONCLUSTERED INDEX IX_Users_UpdatedAt    ON dbo.Users (UpdatedAt);
CREATE NONCLUSTERED INDEX IX_Teachers_UpdatedAt ON dbo.Teachers (UpdatedAt);
CREATE NONCLUSTERED INDEX IX_Schools_UpdatedAt  ON dbo.Schools (UpdatedAt);
CREATE NONCLUSTERED INDEX IX_Courses_UpdatedAt  ON dbo.Courses (UpdatedAt);
CREATE NONCLUSTERED INDEX IX_Problems_UpdatedAt ON dbo.Problems (UpdatedAt);

-- Tối ưu truy vấn khóa ngoại & lọc sự kiện trong ngày trên app.py / extract.py
CREATE NONCLUSTERED INDEX IX_CourseResources_CourseId     ON dbo.CourseResources (CourseId, ResourceType);
CREATE NONCLUSTERED INDEX IX_Problems_ExerciseId          ON dbo.Problems (ExerciseId);
CREATE NONCLUSTERED INDEX IX_Enrollments_EnrollmentAt     ON dbo.Enrollments (EnrollmentAt) INCLUDE (UserId, CourseId);
CREATE NONCLUSTERED INDEX IX_Enrollments_CourseId         ON dbo.Enrollments (CourseId);
CREATE NONCLUSTERED INDEX IX_ProblemSubmissions_SubmitTime ON dbo.ProblemSubmissions (SubmitTime) INCLUDE (UserId, ProblemId, IsCorrect, Attempts, Score);
CREATE NONCLUSTERED INDEX IX_ProblemSubmissions_UserId    ON dbo.ProblemSubmissions (UserId, SubmitTime DESC);
GO



-- Thêm bản ghi
USE OnlineCourseOLTP;
GO

SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @SeedTime DATETIME2(0) = '2020-01-01 00:00:00';

BEGIN TRAN;

-- =============================================================================
-- 1. SCHOOLS
-- =============================================================================
;WITH ValidSchools AS (
    SELECT
        s.SchoolId,
        s.SchoolName,
        COALESCE(NULLIF(LTRIM(RTRIM(s.NameEnglish)), N''), s.SchoolName) AS NameEnglish,
        NULLIF(LTRIM(RTRIM(s.Sign)), N'')  AS Sign,
        NULLIF(LTRIM(RTRIM(s.Motto)), N'') AS Motto,
        ISNULL(s.About, N'') AS About,
        ROW_NUMBER() OVER (PARTITION BY s.SchoolId ORDER BY s.SchoolKey DESC) AS rn
    FROM OnlineCourseDW.gold.DimSchool AS s
    WHERE s.SchoolId IS NOT NULL
      AND s.SchoolName IS NOT NULL
      AND LTRIM(RTRIM(s.SchoolName)) <> N''
      AND NOT EXISTS (SELECT 1 FROM dbo.Schools AS os WHERE os.SchoolId = s.SchoolId)
)
INSERT INTO dbo.Schools (SchoolId, SchoolName, NameEnglish, Sign, Motto, About, UpdatedAt)
SELECT SchoolId, SchoolName, NameEnglish, Sign, Motto, About, @SeedTime
FROM ValidSchools
WHERE rn = 1;

-- =============================================================================
-- 2. TEACHERS
-- =============================================================================
;WITH ValidTeachers AS (
    SELECT
        t.TeacherId,
        t.TeacherName,
        COALESCE(NULLIF(LTRIM(RTRIM(t.NameEnglish)), N''), t.TeacherName) AS NameEnglish,
        ISNULL(NULLIF(LTRIM(RTRIM(t.JobTitle)), N''), N'') AS JobTitle,
        ISNULL(NULLIF(LTRIM(RTRIM(t.OrganizationName)), N''), N'') AS OrganizationName,
        ISNULL(t.About, N'') AS About,
        ROW_NUMBER() OVER (PARTITION BY t.TeacherId ORDER BY t.TeacherKey DESC) AS rn
    FROM OnlineCourseDW.gold.DimTeacher AS t
    WHERE t.IsCurrent = 1
      AND t.TeacherId IS NOT NULL
      AND t.TeacherName IS NOT NULL
      AND LTRIM(RTRIM(t.TeacherName)) <> N''
      AND t.TeacherName <> N'[Chưa cập nhật giảng viên]'
      AND NOT EXISTS (SELECT 1 FROM dbo.Teachers AS ot WHERE ot.TeacherId = t.TeacherId)
)
INSERT INTO dbo.Teachers (TeacherId, TeacherName, NameEnglish, JobTitle, OrganizationName, About, UpdatedAt)
SELECT TeacherId, TeacherName, NameEnglish, JobTitle, OrganizationName, About, @SeedTime
FROM ValidTeachers
WHERE rn = 1;

-- =============================================================================
-- 3. COURSES
-- =============================================================================
;WITH ValidCourses AS (
    SELECT
        c.CourseId,
        c.CourseName,
        ISNULL(c.Prerequisites, N'') AS Prerequisites,
        ISNULL(c.About, N'') AS About,
        ROW_NUMBER() OVER (PARTITION BY c.CourseId ORDER BY c.CourseKey DESC) AS rn
    FROM OnlineCourseDW.gold.DimCourse AS c
    WHERE c.CourseId IS NOT NULL
      AND c.CourseName IS NOT NULL
      AND LTRIM(RTRIM(c.CourseName)) <> N''
      AND c.CourseName <> N'[Chưa cập nhật khóa học]'
      AND NOT EXISTS (SELECT 1 FROM dbo.Courses AS oc WHERE oc.CourseId = c.CourseId)
)
INSERT INTO dbo.Courses (CourseId, CourseName, Prerequisites, About, UpdatedAt)
SELECT CourseId, CourseName, Prerequisites, About, @SeedTime
FROM ValidCourses
WHERE rn = 1;

-- =============================================================================
-- 4. FIELDS & CÁC BẢNG QUAN HỆ N-N
-- =============================================================================
INSERT INTO dbo.Fields (FieldName, UpdatedAt)
SELECT DISTINCT
    LTRIM(RTRIM(df.FieldName)),
    @SeedTime
FROM OnlineCourseDW.gold.DimCourse AS dc
INNER JOIN dbo.Courses AS oc
        ON oc.CourseId = dc.CourseId
INNER JOIN OnlineCourseDW.gold.BridgeCourseField AS bcf
        ON bcf.CourseKey = dc.CourseKey
INNER JOIN OnlineCourseDW.gold.DimField AS df
        ON df.FieldKey = bcf.FieldKey
WHERE df.FieldName IS NOT NULL
  AND LTRIM(RTRIM(df.FieldName)) <> N''
  AND NOT EXISTS (
      SELECT 1 FROM dbo.Fields AS f WHERE f.FieldName = LTRIM(RTRIM(df.FieldName))
  );

INSERT INTO dbo.CourseFields (CourseId, FieldId)
SELECT DISTINCT
    oc.CourseId,
    f.FieldId
FROM OnlineCourseDW.gold.DimCourse AS dc
INNER JOIN dbo.Courses AS oc
        ON oc.CourseId = dc.CourseId
INNER JOIN OnlineCourseDW.gold.BridgeCourseField AS bcf
        ON bcf.CourseKey = dc.CourseKey
INNER JOIN OnlineCourseDW.gold.DimField AS df
        ON df.FieldKey = bcf.FieldKey
INNER JOIN dbo.Fields AS f
        ON f.FieldName = LTRIM(RTRIM(df.FieldName))
WHERE NOT EXISTS (
    SELECT 1 FROM dbo.CourseFields AS cf WHERE cf.CourseId = oc.CourseId AND cf.FieldId = f.FieldId
);

INSERT INTO dbo.CourseSchools (CourseId, SchoolId)
SELECT DISTINCT
    oc.CourseId,
    os.SchoolId
FROM OnlineCourseDW.gold.DimCourse AS dc
INNER JOIN dbo.Courses AS oc
        ON oc.CourseId = dc.CourseId
INNER JOIN OnlineCourseDW.gold.BridgeCourseSchool AS bcs
        ON bcs.CourseKey = dc.CourseKey
INNER JOIN OnlineCourseDW.gold.DimSchool AS ds
        ON ds.SchoolKey = bcs.SchoolKey
INNER JOIN dbo.Schools AS os
        ON os.SchoolId = ds.SchoolId
WHERE NOT EXISTS (
    SELECT 1 FROM dbo.CourseSchools AS cs WHERE cs.CourseId = oc.CourseId AND cs.SchoolId = os.SchoolId
);

INSERT INTO dbo.CourseTeachers (CourseId, TeacherId)
SELECT DISTINCT
    oc.CourseId,
    ot.TeacherId
FROM OnlineCourseDW.gold.DimCourse AS dc
INNER JOIN dbo.Courses AS oc
        ON oc.CourseId = dc.CourseId
INNER JOIN OnlineCourseDW.gold.BridgeCourseTeacher AS bct
        ON bct.CourseKey = dc.CourseKey
INNER JOIN OnlineCourseDW.gold.DimTeacher AS dt
        ON dt.TeacherKey = bct.TeacherKey
       AND dt.IsCurrent = 1
INNER JOIN dbo.Teachers AS ot
        ON ot.TeacherId = dt.TeacherId
WHERE NOT EXISTS (
    SELECT 1 FROM dbo.CourseTeachers AS ct WHERE ct.CourseId = oc.CourseId AND ct.TeacherId = ot.TeacherId
);

-- =============================================================================
-- 5. COURSERESOURCES & PROBLEMS
-- =============================================================================
;WITH LatestResource AS (
    SELECT
        r.ResourceId,
        r.CourseId,
        r.ResourceType,
        COALESCE(
            NULLIF(LTRIM(RTRIM(rt.TitleText)), N''),
            CONCAT(r.ResourceType, N' ', r.ResourceId)
        ) AS ResourceName,
        ISNULL(NULLIF(LTRIM(RTRIM(r.Chapter)), N''), N'Chưa phân chương') AS Chapter,
        ROW_NUMBER() OVER (PARTITION BY r.ResourceId ORDER BY r.ResourceOrdinal, rt.TitleOrdinal) AS rn
    FROM OnlineCourseDW.silver.CourseResource AS r
    INNER JOIN dbo.Courses AS c
            ON c.CourseId = r.CourseId
    LEFT JOIN OnlineCourseDW.silver.CourseResourceTitle AS rt
           ON rt.BatchId = r.BatchId
          AND rt.CourseId = r.CourseId
          AND rt.ResourceOrdinal = r.ResourceOrdinal
    WHERE r.ResourceId IS NOT NULL
      AND LTRIM(RTRIM(r.ResourceId)) <> N''
      AND NOT EXISTS (SELECT 1 FROM dbo.CourseResources AS cr WHERE cr.ResourceId = r.ResourceId)
)
INSERT INTO dbo.CourseResources (ResourceId, CourseId, ResourceType, ResourceName, Chapter, UpdatedAt)
SELECT ResourceId, CourseId, ResourceType, ResourceName, Chapter, @SeedTime
FROM LatestResource
WHERE rn = 1;

;WITH ValidProblems AS (
    SELECT DISTINCT
        ep.ProblemId,
        ep.ExerciseId
    FROM OnlineCourseDW.silver.ExerciseProblem AS ep
    INNER JOIN dbo.CourseResources AS cr
            ON cr.ResourceId = ep.ExerciseId
           AND cr.ResourceType = N'exercise'
    WHERE ep.ProblemId IS NOT NULL
      AND LTRIM(RTRIM(ep.ProblemId)) <> N''
      AND NOT EXISTS (SELECT 1 FROM dbo.Problems AS p WHERE p.ProblemId = ep.ProblemId)
)
INSERT INTO dbo.Problems (ProblemId, ExerciseId, Question, CorrectAns, UpdatedAt)
SELECT
    vp.ProblemId,
    vp.ExerciseId,
    CONCAT(N'Câu hỏi trắc nghiệm (', vp.ProblemId, N')'),
    N'A',
    @SeedTime
FROM ValidProblems AS vp;

-- =============================================================================
-- 6. USERS
-- =============================================================================
;WITH ValidUsers AS (
    SELECT
        u.UserId,
        u.UserName,
        CASE WHEN u.Gender IN (0, 1, 2) THEN u.Gender ELSE 0 END AS Gender,
        ISNULL(NULLIF(LTRIM(RTRIM(u.SchoolText)), N''), N'') AS SchoolName,
        u.YearOfBirth,
        u.UserKey,
        ROW_NUMBER() OVER (PARTITION BY u.UserId ORDER BY u.UserKey DESC) AS rn
    FROM OnlineCourseDW.gold.DimUser AS u
    WHERE u.IsCurrent = 1
      AND u.UserId IS NOT NULL
      AND u.UserName IS NOT NULL
      AND LTRIM(RTRIM(u.UserName)) <> N''
      AND u.UserName <> N'[Chưa cập nhật hồ sơ]'
      AND NOT EXISTS (SELECT 1 FROM dbo.Users AS ou WHERE ou.UserId = u.UserId)
)
INSERT INTO dbo.Users (UserId, UserName, Gender, SchoolName, YearOfBirth, UpdatedAt)
SELECT TOP 1000
    UserId,
    UserName,
    Gender,
    SchoolName,
    YearOfBirth,
    @SeedTime
FROM ValidUsers
WHERE rn = 1
ORDER BY UserKey;

-- =============================================================================
-- 7. ENROLLMENTS & PROBLEMSUBMISSIONS (đúng tên cột thực tế của OLTP)
-- =============================================================================
;WITH SrcEnroll AS (
    SELECT
        e.UserId,
        e.CourseId,
        MIN(e.EnrollmentAt) AS EnrollmentAt
    FROM OnlineCourseDW.silver.Enrollment AS e
    INNER JOIN dbo.Users AS u   ON u.UserId = e.UserId
    INNER JOIN dbo.Courses AS c ON c.CourseId = e.CourseId
    WHERE e.EnrollmentAt IS NOT NULL
    GROUP BY e.UserId, e.CourseId
)
INSERT INTO dbo.Enrollments (UserId, CourseId, EnrollmentAt)
SELECT
    se.UserId,
    se.CourseId,
    se.EnrollmentAt
FROM SrcEnroll AS se
WHERE NOT EXISTS (
    SELECT 1
    FROM dbo.Enrollments AS oe
    WHERE oe.UserId = se.UserId
      AND oe.CourseId = se.CourseId
      AND oe.EnrollmentAt = se.EnrollmentAt
);

;WITH DedupSub AS (
    SELECT
        ps.UserId,
        ps.ProblemId,
        ps.IsCorrect,
        ps.Attempts,
        CAST(ps.Score AS DECIMAL(10, 4)) AS Score,
        ps.SubmitTime,
        ROW_NUMBER() OVER (
            PARTITION BY ps.UserId, ps.ProblemId, ps.SubmitTime
            ORDER BY ps.SourceRecordId DESC
        ) AS rn
    FROM OnlineCourseDW.silver.ProblemSubmission AS ps
    INNER JOIN dbo.Users AS u    ON u.UserId = ps.UserId
    INNER JOIN dbo.Problems AS p ON p.ProblemId = ps.ProblemId
    WHERE ps.SubmitTime IS NOT NULL
)
INSERT INTO dbo.ProblemSubmissions (UserId, ProblemId, IsCorrect, Attempts, Score, SubmitTime)
SELECT
    ds.UserId,
    ds.ProblemId,
    ds.IsCorrect,
    ds.Attempts,
    ds.Score,
    ds.SubmitTime
FROM DedupSub AS ds
WHERE ds.rn = 1;

COMMIT TRAN;
GO

-- Kiểm tra tổng số dòng tất cả bảng ở OLTP
SELECT N'dbo.Schools'            AS TableName, COUNT_BIG(*) AS RowCnt FROM dbo.Schools
UNION ALL SELECT N'dbo.Teachers',           COUNT_BIG(*) FROM dbo.Teachers
UNION ALL SELECT N'dbo.Courses',            COUNT_BIG(*) FROM dbo.Courses
UNION ALL SELECT N'dbo.Fields',             COUNT_BIG(*) FROM dbo.Fields
UNION ALL SELECT N'dbo.CourseFields',       COUNT_BIG(*) FROM dbo.CourseFields
UNION ALL SELECT N'dbo.CourseSchools',      COUNT_BIG(*) FROM dbo.CourseSchools
UNION ALL SELECT N'dbo.CourseTeachers',     COUNT_BIG(*) FROM dbo.CourseTeachers
UNION ALL SELECT N'dbo.CourseResources',    COUNT_BIG(*) FROM dbo.CourseResources
UNION ALL SELECT N'dbo.Problems',           COUNT_BIG(*) FROM dbo.Problems
UNION ALL SELECT N'dbo.Users',              COUNT_BIG(*) FROM dbo.Users
UNION ALL SELECT N'dbo.Enrollments',        COUNT_BIG(*) FROM dbo.Enrollments
UNION ALL SELECT N'dbo.ProblemSubmissions', COUNT_BIG(*) FROM dbo.ProblemSubmissions;
GO

