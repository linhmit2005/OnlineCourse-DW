IF DB_ID(N'OnlineCourseDW') IS NULL
BEGIN
    CREATE DATABASE OnlineCourseDW;
END
GO

USE OnlineCourseDW;
GO

SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

IF SCHEMA_ID(N'ctl') IS NULL EXEC(N'CREATE SCHEMA [ctl]');
IF SCHEMA_ID(N'dq') IS NULL EXEC(N'CREATE SCHEMA [dq]');
GO

IF OBJECT_ID(N'ctl.Batch', N'U') IS NULL
BEGIN
    CREATE TABLE [ctl].[Batch]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [BatchType] NVARCHAR(16) NOT NULL,
        [BatchMonth] DATE NULL,
        [SourceCompleteness] NVARCHAR(16) NOT NULL,
        [Status] NVARCHAR(20) NOT NULL
            CONSTRAINT [DF_ctl_Batch_Status] DEFAULT (N'Pending'),
        [CreatedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_ctl_Batch_CreatedAtUtc] DEFAULT (SYSUTCDATETIME()),
        [StartedAtUtc] DATETIME2(3) NULL,
        [CompletedAtUtc] DATETIME2(3) NULL,
        [LastError] NVARCHAR(2000) NULL,
        CONSTRAINT [PK_ctl_Batch] PRIMARY KEY CLUSTERED ([BatchId]),
        CONSTRAINT [CK_ctl_Batch_Type]
            CHECK ([BatchType] IN (N'Event', N'Reference')),
        CONSTRAINT [CK_ctl_Batch_Completeness]
            CHECK ([SourceCompleteness] IN (N'Complete', N'Partial')),
        CONSTRAINT [CK_ctl_Batch_Status]
            CHECK ([Status] IN (N'Pending', N'Running', N'Succeeded', N'Failed')),
        CONSTRAINT [CK_ctl_Batch_RunTimes]
            CHECK
            (
                [CompletedAtUtc] IS NULL
                OR [StartedAtUtc] IS NULL
                OR [CompletedAtUtc] >= [StartedAtUtc]
            )
    );
END;
GO

IF OBJECT_ID(N'ctl.BatchFile', N'U') IS NULL
BEGIN
    CREATE TABLE [ctl].[BatchFile]
    (
        [BatchId] NVARCHAR(64) NOT NULL,
        [SourceName] NVARCHAR(64) NOT NULL,
        [SourceFile] NVARCHAR(260) NOT NULL,
        [ExpectedRecords] BIGINT NULL,
        [LoadedRecords] BIGINT NOT NULL
            CONSTRAINT [DF_ctl_BatchFile_LoadedRecords] DEFAULT (0),
        [FileSizeBytes] BIGINT NULL,
        [IsComplete] BIT NOT NULL,
        [Status] NVARCHAR(20) NOT NULL
            CONSTRAINT [DF_ctl_BatchFile_Status] DEFAULT (N'Pending'),
        [UpdatedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_ctl_BatchFile_UpdatedAtUtc] DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [PK_ctl_BatchFile]
            PRIMARY KEY CLUSTERED ([BatchId], [SourceName]),
        CONSTRAINT [FK_ctl_BatchFile_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [CK_ctl_BatchFile_Counts]
            CHECK
            (
                [LoadedRecords] >= 0
                AND ([ExpectedRecords] IS NULL OR [ExpectedRecords] >= 0)
                AND ([FileSizeBytes] IS NULL OR [FileSizeBytes] >= 0)
            ),
        CONSTRAINT [CK_ctl_BatchFile_Status]
            CHECK ([Status] IN (N'Pending', N'Loaded', N'Failed'))
    );
END;
GO

IF OBJECT_ID(N'ctl.BatchRun', N'U') IS NULL
BEGIN
    CREATE TABLE [ctl].[BatchRun]
    (
        [BatchRunId] BIGINT IDENTITY(1,1) NOT NULL,
        [BatchId] NVARCHAR(64) NOT NULL,
        [AttemptNumber] INT NOT NULL,
        [AirflowRunId] NVARCHAR(250) NULL,
        [Status] NVARCHAR(20) NOT NULL,
        [StartedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_ctl_BatchRun_StartedAtUtc] DEFAULT (SYSUTCDATETIME()),
        [CompletedAtUtc] DATETIME2(3) NULL,
        [ErrorMessage] NVARCHAR(2000) NULL,
        CONSTRAINT [PK_ctl_BatchRun]
            PRIMARY KEY CLUSTERED ([BatchRunId]),
        CONSTRAINT [UQ_ctl_BatchRun_Batch_Attempt]
            UNIQUE ([BatchId], [AttemptNumber]),
        CONSTRAINT [FK_ctl_BatchRun_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [CK_ctl_BatchRun_Attempt]
            CHECK ([AttemptNumber] > 0),
        CONSTRAINT [CK_ctl_BatchRun_Status]
            CHECK ([Status] IN (N'Running', N'Succeeded', N'Failed'))
    );
END;
GO

IF OBJECT_ID(N'dq.RejectRecord', N'U') IS NULL
BEGIN
    CREATE TABLE [dq].[RejectRecord]
    (
        [RejectId] BIGINT IDENTITY(1,1) NOT NULL,
        [BatchId] NVARCHAR(64) NOT NULL,
        [LayerName] NVARCHAR(16) NOT NULL,
        [SourceName] NVARCHAR(64) NOT NULL,
        [SourceRowNumber] BIGINT NULL,
        [EventOrdinal] INT NULL,
        [SourceRecordId] BIGINT NULL,
        [RejectCode] NVARCHAR(64) NOT NULL,
        [RejectReason] NVARCHAR(2000) NOT NULL,
        [RejectedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_dq_RejectRecord_RejectedAtUtc]
            DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [PK_dq_RejectRecord]
            PRIMARY KEY CLUSTERED ([RejectId]),
        CONSTRAINT [FK_dq_RejectRecord_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [CK_dq_RejectRecord_Layer]
            CHECK ([LayerName] IN (N'Bronze', N'Silver', N'Gold'))
    );
END;
GO

IF OBJECT_ID(N'dq.BatchCheck', N'U') IS NULL
BEGIN
    CREATE TABLE [dq].[BatchCheck]
    (
        [BatchRunId] BIGINT NOT NULL,
        [CheckName] NVARCHAR(128) NOT NULL,
        [Severity] NVARCHAR(16) NOT NULL,
        [RowsChecked] BIGINT NOT NULL,
        [RowsFailed] BIGINT NOT NULL,
        [FailureThreshold] DECIMAL(9,6) NULL,
        [Passed] BIT NOT NULL,
        [Details] NVARCHAR(2000) NULL,
        [CheckedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_dq_BatchCheck_CheckedAtUtc]
            DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [PK_dq_BatchCheck]
            PRIMARY KEY CLUSTERED ([BatchRunId], [CheckName]),
        CONSTRAINT [FK_dq_BatchCheck_BatchRun]
            FOREIGN KEY ([BatchRunId]) REFERENCES [ctl].[BatchRun] ([BatchRunId]),
        CONSTRAINT [CK_dq_BatchCheck_Counts]
            CHECK
            (
                [RowsChecked] >= 0
                AND [RowsFailed] >= 0
                AND [RowsFailed] <= [RowsChecked]
            ),
        CONSTRAINT [CK_dq_BatchCheck_Severity]
            CHECK ([Severity] IN (N'Info', N'Warning', N'Error'))
    );
END;
GO

