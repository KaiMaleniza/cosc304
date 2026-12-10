USE orders;
go

IF OBJECT_ID(N'dbo.shipment', N'U') IS NULL
BEGIN
    THROW 51000, 'The shipment table is required before applying the orderId migration.', 1;
END;
go

IF COL_LENGTH(N'dbo.shipment', N'orderId') IS NULL
BEGIN
    ALTER TABLE dbo.shipment ADD orderId INT NULL;
END;
go
