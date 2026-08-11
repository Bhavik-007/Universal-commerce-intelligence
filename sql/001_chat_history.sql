/* Run once against EnterpriseRetailDB before starting the worker. */
IF OBJECT_ID(N'dbo.ChatMessages', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ChatMessages (
        Id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        EventId NVARCHAR(64) NOT NULL,
        ConversationId NVARCHAR(64) NOT NULL,
        UserId NVARCHAR(100) NOT NULL,
        SenderRole NVARCHAR(20) NOT NULL,
        MessageContent NVARCHAR(MAX) NOT NULL,
        CreatedAt DATETIME2(3) NOT NULL CONSTRAINT DF_ChatMessages_CreatedAt DEFAULT SYSUTCDATETIME(),
        CONSTRAINT CK_ChatMessages_SenderRole CHECK (SenderRole IN ('user', 'assistant')),
        CONSTRAINT UQ_ChatMessages_EventRole UNIQUE (EventId, SenderRole)
    );
END
GO

/* ChatMessages deliberately avoids the incompatible legacy ChatHistory schemas
   used by earlier versions of this project. */
