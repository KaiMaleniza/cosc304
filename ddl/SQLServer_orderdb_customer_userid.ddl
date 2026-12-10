USE orders;
go

SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_PADDING ON;
SET ANSI_WARNINGS ON;
SET ARITHABORT ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET NUMERIC_ROUNDABORT OFF;
go

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE name = N'UX_customer_userid'
      AND object_id = OBJECT_ID(N'dbo.customer')
)
BEGIN
    CREATE UNIQUE INDEX UX_customer_userid
        ON dbo.customer(userid)
        WHERE userid IS NOT NULL AND userid <> '';
END;
go
