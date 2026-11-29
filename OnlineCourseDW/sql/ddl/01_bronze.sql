-- Review only. Do not execute until the DDL is approved.
-- SQL Server 2025 supports the native json type; text relationship files use RawPayloadText.
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

IF SCHEMA_ID(N'bronze') IS NULL EXEC(N'CREATE SCHEMA [bronze]');
GO

IF OBJECT_ID(N'bronze.SourceRecord', N'U') IS NULL
BEGIN
    CREATE TABLE [bronze].[SourceRecord]
    (
        [SourceRecordId] BIGINT IDENTITY(1,1) NOT NULL,
        [BatchId] NVARCHAR(64) NOT NULL,
        [SourceName] NVARCHAR(64) NOT NULL,
        [SourceFile] NVARCHAR(260) NOT NULL,
        [SourceRowNumber] BIGINT NOT NULL,
        [RawPayloadJson] JSON NULL,
        [RawPayloadText] NVARCHAR(MAX) NULL,
        [IngestedAtUtc] DATETIME2(3) NOT NULL
            CONSTRAINT [DF_bronze_SourceRecord_IngestedAtUtc]
            DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT [PK_bronze_SourceRecord]
            PRIMARY KEY CLUSTERED ([SourceRecordId]),
        CONSTRAINT [UQ_bronze_SourceRecord_Batch_Source_Row]
            UNIQUE ([BatchId], [SourceName], [SourceRowNumber]),
        CONSTRAINT [FK_bronze_SourceRecord_Batch]
            FOREIGN KEY ([BatchId]) REFERENCES [ctl].[Batch] ([BatchId]),
        CONSTRAINT [CK_bronze_SourceRecord_RowNumber]
            CHECK ([SourceRowNumber] > 0),
        CONSTRAINT [CK_bronze_SourceRecord_OnePayload]
            CHECK
            (
                ([RawPayloadJson] IS NOT NULL AND [RawPayloadText] IS NULL)
                OR
                ([RawPayloadJson] IS NULL AND [RawPayloadText] IS NOT NULL)
            )
    );
END;
GO

IF OBJECT_ID(N'bronze.SourceRecord', N'U') IS NOT NULL
   AND NOT EXISTS
   (
       SELECT 1
       FROM sys.indexes
       WHERE [object_id] = OBJECT_ID(N'bronze.SourceRecord')
         AND [name] = N'IX_bronze_SourceRecord_Batch_IngestedAt'
   )
BEGIN
    CREATE INDEX [IX_bronze_SourceRecord_Batch_IngestedAt]
        ON [bronze].[SourceRecord] ([BatchId], [IngestedAtUtc])
        INCLUDE ([SourceName], [SourceRowNumber]);
END;
GO

