"""SQL Server persistence helpers for the chat pipeline."""
import os

import pyodbc


CREATE_CHAT_MESSAGES_TABLE = """
IF OBJECT_ID(N'dbo.ChatMessages', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ChatMessages (
        Id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        EventId NVARCHAR(64) NOT NULL,
        ConversationId NVARCHAR(64) NOT NULL,
        UserId NVARCHAR(100) NOT NULL,
        SenderRole NVARCHAR(20) NOT NULL,
        MessageContent NVARCHAR(MAX) NOT NULL,
        CreatedAt DATETIME2(3) NOT NULL
            CONSTRAINT DF_ChatMessages_CreatedAt DEFAULT SYSUTCDATETIME(),
        CONSTRAINT CK_ChatMessages_SenderRole CHECK (SenderRole IN ('user', 'assistant')),
        CONSTRAINT UQ_ChatMessages_EventRole UNIQUE (EventId, SenderRole)
    );
END
"""

CREATE_CHAT_INTERACTIONS_TABLE = """
IF OBJECT_ID(N'dbo.ChatInteractions', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ChatInteractions (
        Id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        EventId NVARCHAR(64) NOT NULL CONSTRAINT UQ_ChatInteractions_EventId UNIQUE,
        ConversationId NVARCHAR(64) NOT NULL,
        UserId NVARCHAR(100) NOT NULL,
        UserMessage NVARCHAR(MAX) NOT NULL,
        LLMResponse NVARCHAR(MAX) NULL,
        ProcessingStatus NVARCHAR(20) NOT NULL
            CONSTRAINT DF_ChatInteractions_Status DEFAULT 'processing',
        ErrorDetail NVARCHAR(2000) NULL,
        CreatedAt DATETIME2(3) NOT NULL
            CONSTRAINT DF_ChatInteractions_CreatedAt DEFAULT SYSUTCDATETIME(),
        CompletedAt DATETIME2(3) NULL,
        CONSTRAINT CK_ChatInteractions_Status CHECK (ProcessingStatus IN ('processing', 'completed', 'failed'))
    );
END
"""


def get_connection() -> pyodbc.Connection:
    """Open a short-lived SQL Server connection using environment configuration."""
    driver = os.getenv("SQL_DRIVER", "ODBC Driver 17 for SQL Server")
    server = os.getenv("SQL_SERVER", r"Instance_name")
    database = os.getenv("SQL_DATABASE", "EnterpriseRetailDB")
    trusted_connection = os.getenv("SQL_TRUSTED_CONNECTION", "yes")
    connection_timeout = os.getenv("SQL_CONNECTION_TIMEOUT", "5")
    encrypt = os.getenv("SQL_ENCRYPT", "no")
    trust_server_certificate = os.getenv("SQL_TRUST_SERVER_CERTIFICATE", "yes")

    return pyodbc.connect(
        f"DRIVER={{{driver}}};"
        f"SERVER={server};"
        f"DATABASE={database};"
        f"Trusted_Connection={trusted_connection};"
        f"Encrypt={encrypt};"
        f"TrustServerCertificate={trust_server_certificate};"
        f"Connection Timeout={connection_timeout};"
    )


def save_chat_message(
    *, event_id: str, conversation_id: str, user_id: str, sender_role: str, content: str
) -> None:
    """Save one message exactly once for an event/role pair.

    The unique index in sql/001_chat_history.sql is the final protection against
    duplicate writes when Kafka redelivers an event after a transient failure.
    """
    query = """
        IF NOT EXISTS (
            SELECT 1 FROM dbo.ChatMessages WHERE EventId = ? AND SenderRole = ?
        )
        BEGIN
            INSERT INTO dbo.ChatMessages
                (EventId, ConversationId, UserId, SenderRole, MessageContent, CreatedAt)
            VALUES (?, ?, ?, ?, ?, SYSUTCDATETIME());
        END
    """
    params = (event_id, sender_role, event_id, conversation_id, user_id, sender_role, content)
    with get_connection() as connection:
        cursor = connection.cursor()
        cursor.execute(query, params)
        connection.commit()


def ensure_chat_messages_table() -> None:
    """Create the app-owned table once, without touching legacy ChatHistory."""
    with get_connection() as connection:
        cursor = connection.cursor()
        cursor.execute(CREATE_CHAT_MESSAGES_TABLE)
        cursor.execute(CREATE_CHAT_INTERACTIONS_TABLE)
        connection.commit()


def save_pending_interaction(*, event_id: str, conversation_id: str, user_id: str, user_message: str) -> None:
    """Store the input row once, before the LLM is invoked."""
    query = """
        IF NOT EXISTS (SELECT 1 FROM dbo.ChatInteractions WHERE EventId = ?)
        BEGIN
            INSERT INTO dbo.ChatInteractions
                (EventId, ConversationId, UserId, UserMessage, ProcessingStatus)
            VALUES (?, ?, ?, ?, 'processing');
        END
    """
    with get_connection() as connection:
        connection.cursor().execute(query, (event_id, event_id, conversation_id, user_id, user_message))
        connection.commit()


def complete_interaction(*, event_id: str, llm_response: str) -> None:
    """Attach the final assistant response to its existing input row."""
    with get_connection() as connection:
        connection.cursor().execute(
            """
            UPDATE dbo.ChatInteractions
            SET LLMResponse = ?, ProcessingStatus = 'completed', ErrorDetail = NULL,
                CompletedAt = SYSUTCDATETIME()
            WHERE EventId = ?
            """,
            (llm_response, event_id),
        )
        connection.commit()


def fail_interaction(*, event_id: str, error_detail: str) -> None:
    """Record a visible failure against the input instead of silently losing it."""
    with get_connection() as connection:
        connection.cursor().execute(
            """
            UPDATE dbo.ChatInteractions
            SET ProcessingStatus = 'failed', ErrorDetail = ?
            WHERE EventId = ?
            """,
            (error_detail[:2000], event_id),
        )
        connection.commit()
