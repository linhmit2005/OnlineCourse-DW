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



