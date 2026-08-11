/* One row per user request; the LLM result is written to LLMResponse. */
IF OBJECT_ID(N'dbo.ChatInteractions', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ChatInteractions (
        Id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        EventId NVARCHAR(64) NOT NULL CONSTRAINT UQ_ChatInteractions_EventId UNIQUE,
        ConversationId NVARCHAR(64) NOT NULL,
        UserId NVARCHAR(100) NOT NULL,
        UserMessage NVARCHAR(MAX) NOT NULL,
        LLMResponse NVARCHAR(MAX) NULL,
        ProcessingStatus NVARCHAR(20) NOT NULL CONSTRAINT DF_ChatInteractions_Status DEFAULT 'processing',
        ErrorDetail NVARCHAR(2000) NULL,
        CreatedAt DATETIME2(3) NOT NULL CONSTRAINT DF_ChatInteractions_CreatedAt DEFAULT SYSUTCDATETIME(),
        CompletedAt DATETIME2(3) NULL,
        CONSTRAINT CK_ChatInteractions_Status CHECK (ProcessingStatus IN ('processing', 'completed', 'failed'))
    );
END
GO
