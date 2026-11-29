-- Review only. Do not execute until the DDL is approved.
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

IF SCHEMA_ID(N'silver') IS NULL EXEC(N'CREATE SCHEMA [silver]');
GO

IF OBJECT_ID(N'silver.UserProfile', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[UserProfile]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [UserId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        [UserName] NVARCHAR(256) NULL,
        [Gender] SMALLINT NULL,
        [SchoolName] NVARCHAR(512) NULL,
        [YearOfBirth] SMALLINT NULL,
        [CleanedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_silver_UserProfile_CleanedAtUtc]
            DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [PK_silver_UserProfile]
            PRIMARY KEY CLUSTERED ([BatchId], [UserId]),
        CONSTRAINT [UQ_silver_UserProfile_SourceRecord]
            UNIQUE ([SourceRecordId]),
        CONSTRAINT [FK_silver_UserProfile_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_silver_UserProfile_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId])
    );
END;
GO

IF OBJECT_ID(N'silver.Enrollment', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[Enrollment]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        [EventOrdinal] INT NOT NULL,
        [UserId] NVARCHAR(64) NOT NULL,
        [CourseId] NVARCHAR(64) NOT NULL,
        [EnrollmentAt] DATETIME2(0) NOT NULL,
        [CleanedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_silver_Enrollment_CleanedAtUtc]
            DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [PK_silver_Enrollment]
            PRIMARY KEY CLUSTERED ([BatchId], [SourceRecordId], [EventOrdinal]),
        CONSTRAINT [FK_silver_Enrollment_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_silver_Enrollment_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId]),
        CONSTRAINT [CK_silver_Enrollment_EventOrdinal]
            CHECK ([EventOrdinal] > 0)
    );
END;
GO

IF OBJECT_ID(N'silver.ProblemSubmission', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[ProblemSubmission]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        [LogId] NVARCHAR(64) NOT NULL,
        [ProblemId] NVARCHAR(64) NOT NULL,
        [UserId] NVARCHAR(64) NOT NULL,
        [IsCorrect] BIT NOT NULL,
        [Attempts] INT NOT NULL,
        [Score] DECIMAL(18,6) NULL,
        [SubmitTime] DATETIME2(0) NOT NULL,
        [CleanedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_silver_ProblemSubmission_CleanedAtUtc]
            DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [PK_silver_ProblemSubmission]
            PRIMARY KEY CLUSTERED ([BatchId], [SourceRecordId]),
        CONSTRAINT [FK_silver_ProblemSubmission_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_silver_ProblemSubmission_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId]),
        CONSTRAINT [CK_silver_ProblemSubmission_Attempts]
            CHECK ([Attempts] > 0)
    );
END;
GO

IF OBJECT_ID(N'silver.VideoSegment', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[VideoSegment]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        [SequenceIndex] INT NOT NULL,
        [SegmentIndex] INT NOT NULL,
        [UserId] NVARCHAR(64) NOT NULL,
        [VideoId] NVARCHAR(64) NOT NULL,
        [StartPoint] FLOAT(53) NOT NULL,
        [EndPoint] FLOAT(53) NOT NULL,
        [Speed] FLOAT(53) NOT NULL,
        [LocalStartTime] BIGINT NOT NULL,
        [EventTimeUtc] DATETIME2(0) NOT NULL,
        [CleanedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_silver_VideoSegment_CleanedAtUtc]
            DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [PK_silver_VideoSegment]
            PRIMARY KEY CLUSTERED
            ([BatchId], [SourceRecordId], [SequenceIndex], [SegmentIndex]),
        CONSTRAINT [FK_silver_VideoSegment_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_silver_VideoSegment_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId]),
        CONSTRAINT [CK_silver_VideoSegment_Indexes]
            CHECK ([SequenceIndex] > 0 AND [SegmentIndex] > 0),
        CONSTRAINT [CK_silver_VideoSegment_Points]
            CHECK ([EndPoint] >= [StartPoint] AND [Speed] > 0)
    );
END;
GO

IF OBJECT_ID(N'silver.Course', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[Course]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [CourseId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        [CourseName] NVARCHAR(512) NULL,
        [Prerequisites] NVARCHAR(MAX) NULL,
        [About] NVARCHAR(MAX) NULL,
        [CleanedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_silver_Course_CleanedAtUtc]
            DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [PK_silver_Course]
            PRIMARY KEY CLUSTERED ([BatchId], [CourseId]),
        CONSTRAINT [UQ_silver_Course_SourceRecord] UNIQUE ([SourceRecordId]),
        CONSTRAINT [FK_silver_Course_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_silver_Course_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId])
    );
END;
GO

IF OBJECT_ID(N'silver.Teacher', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[Teacher]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [TeacherId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        [TeacherName] NVARCHAR(256) NULL,
        [NameEnglish] NVARCHAR(256) NULL,
        [JobTitle] NVARCHAR(512) NULL,
        [OrganizationName] NVARCHAR(512) NULL,
        [About] NVARCHAR(MAX) NULL,
        [CleanedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_silver_Teacher_CleanedAtUtc]
            DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [PK_silver_Teacher]
            PRIMARY KEY CLUSTERED ([BatchId], [TeacherId]),
        CONSTRAINT [UQ_silver_Teacher_SourceRecord] UNIQUE ([SourceRecordId]),
        CONSTRAINT [FK_silver_Teacher_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_silver_Teacher_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId])
    );
END;
GO

IF OBJECT_ID(N'silver.School', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[School]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [SchoolId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        [SchoolName] NVARCHAR(512) NULL,
        [NameEnglish] NVARCHAR(512) NULL,
        [Sign] NVARCHAR(128) NULL,
        [Motto] NVARCHAR(512) NULL,
        [About] NVARCHAR(MAX) NULL,
        [CleanedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_silver_School_CleanedAtUtc]
            DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [PK_silver_School]
            PRIMARY KEY CLUSTERED ([BatchId], [SchoolId]),
        CONSTRAINT [UQ_silver_School_SourceRecord] UNIQUE ([SourceRecordId]),
        CONSTRAINT [FK_silver_School_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_silver_School_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId])
    );
END;
GO

IF OBJECT_ID(N'silver.CourseField', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[CourseField]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [CourseId] NVARCHAR(64) NOT NULL,
        [FieldName] NVARCHAR(256) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        CONSTRAINT [PK_silver_CourseField]
            PRIMARY KEY CLUSTERED ([BatchId], [CourseId], [FieldName]),
        CONSTRAINT [FK_silver_CourseField_Course]
            FOREIGN KEY ([BatchId], [CourseId])
            REFERENCES [silver].[Course] ([BatchId], [CourseId]),
        CONSTRAINT [FK_silver_CourseField_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId])
    );
END;
GO

IF OBJECT_ID(N'silver.CourseTeacher', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[CourseTeacher]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [CourseId] NVARCHAR(64) NOT NULL,
        [TeacherId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        CONSTRAINT [PK_silver_CourseTeacher]
            PRIMARY KEY CLUSTERED ([BatchId], [CourseId], [TeacherId]),
        CONSTRAINT [FK_silver_CourseTeacher_Course]
            FOREIGN KEY ([BatchId], [CourseId])
            REFERENCES [silver].[Course] ([BatchId], [CourseId]),
        CONSTRAINT [FK_silver_CourseTeacher_Teacher]
            FOREIGN KEY ([BatchId], [TeacherId])
            REFERENCES [silver].[Teacher] ([BatchId], [TeacherId]),
        CONSTRAINT [FK_silver_CourseTeacher_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId])
    );
END;
GO

IF OBJECT_ID(N'silver.CourseSchool', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[CourseSchool]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [CourseId] NVARCHAR(64) NOT NULL,
        [SchoolId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        CONSTRAINT [PK_silver_CourseSchool]
            PRIMARY KEY CLUSTERED ([BatchId], [CourseId], [SchoolId]),
        CONSTRAINT [FK_silver_CourseSchool_Course]
            FOREIGN KEY ([BatchId], [CourseId])
            REFERENCES [silver].[Course] ([BatchId], [CourseId]),
        CONSTRAINT [FK_silver_CourseSchool_School]
            FOREIGN KEY ([BatchId], [SchoolId])
            REFERENCES [silver].[School] ([BatchId], [SchoolId]),
        CONSTRAINT [FK_silver_CourseSchool_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId])
    );
END;
GO

IF OBJECT_ID(N'silver.CourseResource', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[CourseResource]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [CourseId] NVARCHAR(64) NOT NULL,
        [ResourceOrdinal] INT NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        [ResourceId] NVARCHAR(64) NOT NULL,
        [ResourceType] NVARCHAR(20) NOT NULL,
        [Chapter] NVARCHAR(64) NULL,
        CONSTRAINT [PK_silver_CourseResource]
            PRIMARY KEY CLUSTERED ([BatchId], [CourseId], [ResourceOrdinal]),
        CONSTRAINT [FK_silver_CourseResource_Course]
            FOREIGN KEY ([BatchId], [CourseId])
            REFERENCES [silver].[Course] ([BatchId], [CourseId]),
        CONSTRAINT [FK_silver_CourseResource_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId]),
        CONSTRAINT [CK_silver_CourseResource_Ordinal]
            CHECK ([ResourceOrdinal] > 0)
    );
END;
GO

IF OBJECT_ID(N'silver.CourseResourceTitle', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[CourseResourceTitle]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [CourseId] NVARCHAR(64) NOT NULL,
        [ResourceOrdinal] INT NOT NULL,
        [TitleOrdinal] INT NOT NULL,
        [TitleText] NVARCHAR(1000) NULL,
        CONSTRAINT [PK_silver_CourseResourceTitle]
            PRIMARY KEY CLUSTERED
            ([BatchId], [CourseId], [ResourceOrdinal], [TitleOrdinal]),
        CONSTRAINT [FK_silver_CourseResourceTitle_Resource]
            FOREIGN KEY ([BatchId], [CourseId], [ResourceOrdinal])
            REFERENCES [silver].[CourseResource]
                ([BatchId], [CourseId], [ResourceOrdinal]),
        CONSTRAINT [CK_silver_CourseResourceTitle_Ordinal]
            CHECK ([TitleOrdinal] > 0)
    );
END;
GO

IF OBJECT_ID(N'silver.ExerciseProblem', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[ExerciseProblem]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [ExerciseId] NVARCHAR(64) NOT NULL,
        [ProblemId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        CONSTRAINT [PK_silver_ExerciseProblem]
            PRIMARY KEY CLUSTERED ([BatchId], [ExerciseId], [ProblemId]),
        CONSTRAINT [FK_silver_ExerciseProblem_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_silver_ExerciseProblem_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId])
    );
END;
GO

IF OBJECT_ID(N'silver.VideoIdCcid', N'U') IS NULL
BEGIN
    CREATE TABLE [silver].[VideoIdCcid]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [VideoId] NVARCHAR(64) NOT NULL,
        [Ccid] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        CONSTRAINT [PK_silver_VideoIdCcid]
            PRIMARY KEY CLUSTERED ([BatchId], [VideoId], [Ccid]),
        CONSTRAINT [FK_silver_VideoIdCcid_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_silver_VideoIdCcid_SourceRecord]
            FOREIGN KEY ([SourceRecordId])
            REFERENCES [bronze].[SourceRecord] ([SourceRecordId])
    );
END;
GO

IF OBJECT_ID(N'silver.Enrollment', N'U') IS NOT NULL
   AND NOT EXISTS
   (
       SELECT 1 FROM sys.indexes
       WHERE [object_id] = OBJECT_ID(N'silver.Enrollment')
         AND [name] = N'IX_silver_Enrollment_Date'
   )
BEGIN
    CREATE INDEX [IX_silver_Enrollment_Date]
        ON [silver].[Enrollment] ([EnrollmentAt])
        INCLUDE ([BatchId], [UserId], [CourseId]);
END;
GO

IF OBJECT_ID(N'silver.ProblemSubmission', N'U') IS NOT NULL
   AND NOT EXISTS
   (
       SELECT 1 FROM sys.indexes
       WHERE [object_id] = OBJECT_ID(N'silver.ProblemSubmission')
         AND [name] = N'IX_silver_ProblemSubmission_Time'
   )
BEGIN
    CREATE INDEX [IX_silver_ProblemSubmission_Time]
        ON [silver].[ProblemSubmission] ([SubmitTime])
        INCLUDE ([BatchId], [UserId], [ProblemId], [IsCorrect]);
END;
GO

IF OBJECT_ID(N'silver.VideoSegment', N'U') IS NOT NULL
   AND NOT EXISTS
   (
       SELECT 1 FROM sys.indexes
       WHERE [object_id] = OBJECT_ID(N'silver.VideoSegment')
         AND [name] = N'IX_silver_VideoSegment_Time'
   )
BEGIN
    CREATE INDEX [IX_silver_VideoSegment_Time]
        ON [silver].[VideoSegment] ([EventTimeUtc])
        INCLUDE ([BatchId], [UserId], [VideoId]);
END;
GO

ALTER TABLE silver.Course ADD NameEnglish NVARCHAR(512);
ALTER TABLE silver.UserProfile ADD NameEnglish NVARCHAR(256);
ALTER TABLE silver.CourseField ADD NameEnglish NVARCHAR(256);

IF COL_LENGTH(N'silver.Course', N'NameEnglish') IS NULL
    ALTER TABLE silver.Course ADD NameEnglish NVARCHAR(512) NULL;

IF COL_LENGTH(N'silver.CourseField', N'NameEnglish') IS NULL
    ALTER TABLE silver.CourseField ADD NameEnglish NVARCHAR(256) NULL;

IF COL_LENGTH(N'silver.UserProfile', N'NameEnglish') IS NULL
    ALTER TABLE silver.UserProfile ADD NameEnglish NVARCHAR(256) NULL;

IF COL_LENGTH(N'silver.UserProfile', N'SchoolNameEnglish') IS NULL
    ALTER TABLE silver.UserProfile ADD SchoolNameEnglish NVARCHAR(512) NULL;
GO