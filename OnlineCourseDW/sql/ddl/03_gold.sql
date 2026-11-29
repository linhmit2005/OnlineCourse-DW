-- Review only. Do not execute until the DDL is approved.
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

IF SCHEMA_ID(N'gold') IS NULL EXEC(N'CREATE SCHEMA [gold]');
GO

IF OBJECT_ID(N'gold.DimDate', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[DimDate]
    (
        [DateKey] INT NOT NULL,
        [DateValue] DATE NOT NULL,
        [CalendarYear] SMALLINT NOT NULL,
        [CalendarQuarter] TINYINT NOT NULL,
        [CalendarMonth] TINYINT NOT NULL,
        [MonthName] NVARCHAR(20) NOT NULL,
        [DayOfMonth] TINYINT NOT NULL,
        [DayOfWeek] TINYINT NOT NULL,
        [IsWeekend] BIT NOT NULL,
        CONSTRAINT [PK_gold_DimDate] PRIMARY KEY CLUSTERED ([DateKey]),
        CONSTRAINT [UQ_gold_DimDate_DateValue] UNIQUE ([DateValue]),
        CONSTRAINT [CK_gold_DimDate_DateKey]
            CHECK ([DateKey] = CONVERT(INT, CONVERT(CHAR(8), [DateValue], 112))
                AND [CalendarQuarter] BETWEEN 1 AND 4
                AND [CalendarMonth] BETWEEN 1 AND 12
                AND [DayOfMonth] BETWEEN 1 AND 31
                AND [DayOfWeek] BETWEEN 1 AND 7)
    );
END;
GO

IF OBJECT_ID(N'gold.DimUser', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[DimUser]
    (
        [UserKey] BIGINT IDENTITY(1,1) NOT NULL,
        [UserId] NVARCHAR(64) NOT NULL,
        [UserName] NVARCHAR(256) NULL,
        [Gender] SMALLINT NULL,
        [SchoolText] NVARCHAR(512) NULL,
        [YearOfBirth] SMALLINT NULL,
        [ValidFromUtc] DATETIME2(0) NOT NULL,
        [ValidToUtc] DATETIME2(0) NOT NULL,
        [IsCurrent] BIT NOT NULL,
        [AttributeHash] BINARY(32) NOT NULL,
        CONSTRAINT [PK_gold_DimUser] PRIMARY KEY CLUSTERED ([UserKey]),
        CONSTRAINT [CK_gold_DimUser_Validity]
            CHECK ([ValidToUtc] > [ValidFromUtc])
    );
END;
GO

IF OBJECT_ID(N'gold.DimUser', N'U') IS NOT NULL
   AND NOT EXISTS
   (
       SELECT 1 FROM sys.indexes
       WHERE [object_id] = OBJECT_ID(N'gold.DimUser')
         AND [name] = N'UX_gold_DimUser_Current'
   )
BEGIN
    CREATE UNIQUE INDEX [UX_gold_DimUser_Current]
        ON [gold].[DimUser] ([UserId])
        WHERE [IsCurrent] = 1;
END;
GO

IF OBJECT_ID(N'gold.DimCourse', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[DimCourse]
    (
        [CourseKey] BIGINT IDENTITY(1,1) NOT NULL,
        [CourseId] NVARCHAR(64) NOT NULL,
        [CourseName] NVARCHAR(512) NULL,
        [Prerequisites] NVARCHAR(MAX) NULL,
        [About] NVARCHAR(MAX) NULL,
        CONSTRAINT [PK_gold_DimCourse] PRIMARY KEY CLUSTERED ([CourseKey]),
        CONSTRAINT [UQ_gold_DimCourse_CourseId] UNIQUE ([CourseId])
    );
END;
GO

IF OBJECT_ID(N'gold.DimTeacher', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[DimTeacher]
    (
        [TeacherKey] BIGINT IDENTITY(1,1) NOT NULL,
        [TeacherId] NVARCHAR(64) NOT NULL,
        [TeacherName] NVARCHAR(256) NULL,
        [NameEnglish] NVARCHAR(256) NULL,
        [JobTitle] NVARCHAR(512) NULL,
        [OrganizationName] NVARCHAR(512) NULL,
        [About] NVARCHAR(MAX) NULL,
        [ValidFromUtc] DATETIME2(0) NOT NULL,
        [ValidToUtc] DATETIME2(0) NOT NULL,
        [IsCurrent] BIT NOT NULL,
        [AttributeHash] BINARY(32) NOT NULL,
        CONSTRAINT [PK_gold_DimTeacher]
            PRIMARY KEY CLUSTERED ([TeacherKey]),
        CONSTRAINT [CK_gold_DimTeacher_Validity]
            CHECK ([ValidToUtc] > [ValidFromUtc])
    );
END;
GO

IF OBJECT_ID(N'gold.DimTeacher', N'U') IS NOT NULL
   AND NOT EXISTS
   (
       SELECT 1 FROM sys.indexes
       WHERE [object_id] = OBJECT_ID(N'gold.DimTeacher')
         AND [name] = N'UX_gold_DimTeacher_Current'
   )
BEGIN
    CREATE UNIQUE INDEX [UX_gold_DimTeacher_Current]
        ON [gold].[DimTeacher] ([TeacherId])
        WHERE [IsCurrent] = 1;
END;
GO

IF OBJECT_ID(N'gold.DimSchool', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[DimSchool]
    (
        [SchoolKey] BIGINT IDENTITY(1,1) NOT NULL,
        [SchoolId] NVARCHAR(64) NOT NULL,
        [SchoolName] NVARCHAR(512) NULL,
        [NameEnglish] NVARCHAR(512) NULL,
        [Sign] NVARCHAR(128) NULL,
        [Motto] NVARCHAR(512) NULL,
        [About] NVARCHAR(MAX) NULL,
        CONSTRAINT [PK_gold_DimSchool] PRIMARY KEY CLUSTERED ([SchoolKey]),
        CONSTRAINT [UQ_gold_DimSchool_SchoolId] UNIQUE ([SchoolId])
    );
END;
GO

IF OBJECT_ID(N'gold.DimField', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[DimField]
    (
        [FieldKey] BIGINT IDENTITY(1,1) NOT NULL,
        [FieldName] NVARCHAR(256) NOT NULL,
        CONSTRAINT [PK_gold_DimField] PRIMARY KEY CLUSTERED ([FieldKey]),
        CONSTRAINT [UQ_gold_DimField_FieldName] UNIQUE ([FieldName])
    );
END;
GO

IF OBJECT_ID(N'gold.DimResource', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[DimResource]
    (
        [ResourceKey] BIGINT IDENTITY(1,1) NOT NULL,
        [ResourceId] NVARCHAR(64) NOT NULL,
        [ResourceType] NVARCHAR(20) NOT NULL,
        [ResourceName] NVARCHAR(1000) NULL,
        [Chapter] NVARCHAR(64) NULL,
        CONSTRAINT [PK_gold_DimResource]
            PRIMARY KEY CLUSTERED ([ResourceKey]),
        CONSTRAINT [UQ_gold_DimResource_ResourceId]
            UNIQUE ([ResourceId])
    );
END;
GO

IF OBJECT_ID(N'gold.DimProblem', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[DimProblem]
    (
        [ProblemKey] BIGINT IDENTITY(1,1) NOT NULL,
        [ProblemId] NVARCHAR(64) NOT NULL,
        CONSTRAINT [PK_gold_DimProblem] PRIMARY KEY CLUSTERED ([ProblemKey]),
        CONSTRAINT [UQ_gold_DimProblem_ProblemId] UNIQUE ([ProblemId])
    );
END;
GO

IF OBJECT_ID(N'gold.BridgeCourseTeacher', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[BridgeCourseTeacher]
    (
        [CourseKey] BIGINT NOT NULL,
        [TeacherKey] BIGINT NOT NULL,
        CONSTRAINT [PK_gold_BridgeCourseTeacher]
            PRIMARY KEY CLUSTERED ([CourseKey], [TeacherKey]),
        CONSTRAINT [FK_gold_BridgeCourseTeacher_Course]
            FOREIGN KEY ([CourseKey]) REFERENCES [gold].[DimCourse] ([CourseKey]),
        CONSTRAINT [FK_gold_BridgeCourseTeacher_Teacher]
            FOREIGN KEY ([TeacherKey]) REFERENCES [gold].[DimTeacher] ([TeacherKey])
    );
END;
GO

IF OBJECT_ID(N'gold.BridgeCourseSchool', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[BridgeCourseSchool]
    (
        [CourseKey] BIGINT NOT NULL,
        [SchoolKey] BIGINT NOT NULL,
        CONSTRAINT [PK_gold_BridgeCourseSchool]
            PRIMARY KEY CLUSTERED ([CourseKey], [SchoolKey]),
        CONSTRAINT [FK_gold_BridgeCourseSchool_Course]
            FOREIGN KEY ([CourseKey]) REFERENCES [gold].[DimCourse] ([CourseKey]),
        CONSTRAINT [FK_gold_BridgeCourseSchool_School]
            FOREIGN KEY ([SchoolKey]) REFERENCES [gold].[DimSchool] ([SchoolKey])
    );
END;
GO

IF OBJECT_ID(N'gold.BridgeCourseField', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[BridgeCourseField]
    (
        [CourseKey] BIGINT NOT NULL,
        [FieldKey] BIGINT NOT NULL,
        CONSTRAINT [PK_gold_BridgeCourseField]
            PRIMARY KEY CLUSTERED ([CourseKey], [FieldKey]),
        CONSTRAINT [FK_gold_BridgeCourseField_Course]
            FOREIGN KEY ([CourseKey]) REFERENCES [gold].[DimCourse] ([CourseKey]),
        CONSTRAINT [FK_gold_BridgeCourseField_Field]
            FOREIGN KEY ([FieldKey]) REFERENCES [gold].[DimField] ([FieldKey])
    );
END;
GO

IF OBJECT_ID(N'gold.BridgeCourseResource', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[BridgeCourseResource]
    (
        [CourseKey] BIGINT NOT NULL,
        [ResourceKey] BIGINT NOT NULL,
        CONSTRAINT [PK_gold_BridgeCourseResource]
            PRIMARY KEY CLUSTERED ([CourseKey], [ResourceKey]),
        CONSTRAINT [FK_gold_BridgeCourseResource_Course]
            FOREIGN KEY ([CourseKey]) REFERENCES [gold].[DimCourse] ([CourseKey]),
        CONSTRAINT [FK_gold_BridgeCourseResource_Resource]
            FOREIGN KEY ([ResourceKey]) REFERENCES [gold].[DimResource] ([ResourceKey])
    );
END;
GO

IF OBJECT_ID(N'gold.BridgeCourseProblem', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[BridgeCourseProblem]
    (
        [CourseKey] BIGINT NOT NULL,
        [ProblemKey] BIGINT NOT NULL,
        CONSTRAINT [PK_gold_BridgeCourseProblem]
            PRIMARY KEY CLUSTERED ([CourseKey], [ProblemKey]),
        CONSTRAINT [FK_gold_BridgeCourseProblem_Course]
            FOREIGN KEY ([CourseKey]) REFERENCES [gold].[DimCourse] ([CourseKey]),
        CONSTRAINT [FK_gold_BridgeCourseProblem_Problem]
            FOREIGN KEY ([ProblemKey]) REFERENCES [gold].[DimProblem] ([ProblemKey])
    );
END;
GO

IF OBJECT_ID(N'gold.FactEnrollment', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[FactEnrollment]
    (
        [EnrollmentFactKey] BIGINT IDENTITY(1,1) NOT NULL,
        [BatchId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        [EventOrdinal] INT NOT NULL,
        [DateKey] INT NOT NULL,
        [EventDateTime] DATETIME2(0) NOT NULL,
        [UserKey] BIGINT NOT NULL,
        [CourseKey] BIGINT NOT NULL,
        [EnrollmentCount] TINYINT NOT NULL
            CONSTRAINT [DF_gold_FactEnrollment_Count] DEFAULT (1),
        CONSTRAINT [PK_gold_FactEnrollment]
            PRIMARY KEY CLUSTERED ([EnrollmentFactKey]),
        CONSTRAINT [UQ_gold_FactEnrollment_SourceEvent]
            UNIQUE ([BatchId], [SourceRecordId], [EventOrdinal]),
        CONSTRAINT [FK_gold_FactEnrollment_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_gold_FactEnrollment_Date]
            FOREIGN KEY ([DateKey]) REFERENCES [gold].[DimDate] ([DateKey]),
        CONSTRAINT [FK_gold_FactEnrollment_User]
            FOREIGN KEY ([UserKey]) REFERENCES [gold].[DimUser] ([UserKey]),
        CONSTRAINT [FK_gold_FactEnrollment_Course]
            FOREIGN KEY ([CourseKey]) REFERENCES [gold].[DimCourse] ([CourseKey])
    );
END;
GO

IF OBJECT_ID(N'gold.FactProblemSubmission', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[FactProblemSubmission]
    (
        [ProblemSubmissionFactKey] BIGINT IDENTITY(1,1) NOT NULL,
        [BatchId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        [DateKey] INT NOT NULL,
        [SubmitTime] DATETIME2(0) NOT NULL,
        [UserKey] BIGINT NOT NULL,
        [ProblemKey] BIGINT NOT NULL,
        [IsCorrect] BIT NOT NULL,
        [Attempts] INT NOT NULL,
        [Score] DECIMAL(18,6) NULL,
        [SubmissionCount] TINYINT NOT NULL
            CONSTRAINT [DF_gold_FactProblemSubmission_Count] DEFAULT (1),
        CONSTRAINT [PK_gold_FactProblemSubmission]
            PRIMARY KEY CLUSTERED ([ProblemSubmissionFactKey]),
        CONSTRAINT [UQ_gold_FactProblemSubmission_SourceRecord]
            UNIQUE ([BatchId], [SourceRecordId]),
        CONSTRAINT [FK_gold_FactProblemSubmission_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_gold_FactProblemSubmission_Date]
            FOREIGN KEY ([DateKey]) REFERENCES [gold].[DimDate] ([DateKey]),
        CONSTRAINT [FK_gold_FactProblemSubmission_User]
            FOREIGN KEY ([UserKey]) REFERENCES [gold].[DimUser] ([UserKey]),
        CONSTRAINT [FK_gold_FactProblemSubmission_Problem]
            FOREIGN KEY ([ProblemKey]) REFERENCES [gold].[DimProblem] ([ProblemKey]),
        CONSTRAINT [CK_gold_FactProblemSubmission_Attempts]
            CHECK ([Attempts] > 0)
    );
END;
GO

IF OBJECT_ID(N'gold.FactVideoSegment', N'U') IS NULL
BEGIN
    CREATE TABLE [gold].[FactVideoSegment]
    (
        [VideoSegmentFactKey] BIGINT IDENTITY(1,1) NOT NULL,
        [BatchId] NVARCHAR(64) NOT NULL,
        [SourceRecordId] BIGINT NOT NULL,
        [SequenceIndex] INT NOT NULL,
        [SegmentIndex] INT NOT NULL,
        [DateKey] INT NOT NULL,
        [EventTimeUtc] DATETIME2(0) NOT NULL,
        [UserKey] BIGINT NOT NULL,
        [ResourceKey] BIGINT NOT NULL,
        [StartPoint] FLOAT(53) NOT NULL,
        [EndPoint] FLOAT(53) NOT NULL,
        [Speed] FLOAT(53) NOT NULL,
        [SegmentCount] TINYINT NOT NULL
            CONSTRAINT [DF_gold_FactVideoSegment_Count] DEFAULT (1),
        CONSTRAINT [PK_gold_FactVideoSegment]
            PRIMARY KEY CLUSTERED ([VideoSegmentFactKey]),
        CONSTRAINT [UQ_gold_FactVideoSegment_SourceEvent]
            UNIQUE
            ([BatchId], [SourceRecordId], [SequenceIndex], [SegmentIndex]),
        CONSTRAINT [FK_gold_FactVideoSegment_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [FK_gold_FactVideoSegment_Date]
            FOREIGN KEY ([DateKey]) REFERENCES [gold].[DimDate] ([DateKey]),
        CONSTRAINT [FK_gold_FactVideoSegment_User]
            FOREIGN KEY ([UserKey]) REFERENCES [gold].[DimUser] ([UserKey]),
        CONSTRAINT [FK_gold_FactVideoSegment_Resource]
            FOREIGN KEY ([ResourceKey]) REFERENCES [gold].[DimResource] ([ResourceKey]),
        CONSTRAINT [CK_gold_FactVideoSegment_Indexes]
            CHECK ([SequenceIndex] > 0 AND [SegmentIndex] > 0),
        CONSTRAINT [CK_gold_FactVideoSegment_Points]
            CHECK ([EndPoint] >= [StartPoint] AND [Speed] > 0)
    );
END;
GO

IF OBJECT_ID(N'gold.FactEnrollment', N'U') IS NOT NULL
   AND NOT EXISTS
   (
       SELECT 1 FROM sys.indexes
       WHERE [object_id] = OBJECT_ID(N'gold.FactEnrollment')
         AND [name] = N'IX_gold_FactEnrollment_Date_Course'
   )
BEGIN
    CREATE INDEX [IX_gold_FactEnrollment_Date_Course]
        ON [gold].[FactEnrollment] ([DateKey], [CourseKey])
        INCLUDE ([UserKey], [EnrollmentCount]);
END;
GO

IF OBJECT_ID(N'gold.FactProblemSubmission', N'U') IS NOT NULL
   AND NOT EXISTS
   (
       SELECT 1 FROM sys.indexes
       WHERE [object_id] = OBJECT_ID(N'gold.FactProblemSubmission')
         AND [name] = N'IX_gold_FactProblemSubmission_Date_Problem'
   )
BEGIN
    CREATE INDEX [IX_gold_FactProblemSubmission_Date_Problem]
        ON [gold].[FactProblemSubmission] ([DateKey], [ProblemKey])
        INCLUDE ([UserKey], [IsCorrect], [Attempts], [Score]);
END;
GO

IF OBJECT_ID(N'gold.FactVideoSegment', N'U') IS NOT NULL
   AND NOT EXISTS
   (
       SELECT 1 FROM sys.indexes
       WHERE [object_id] = OBJECT_ID(N'gold.FactVideoSegment')
         AND [name] = N'IX_gold_FactVideoSegment_Date_Resource'
   )
BEGIN
    CREATE INDEX [IX_gold_FactVideoSegment_Date_Resource]
        ON [gold].[FactVideoSegment] ([DateKey], [ResourceKey])
        INCLUDE ([UserKey], [StartPoint], [EndPoint], [Speed]);
END;
GO

