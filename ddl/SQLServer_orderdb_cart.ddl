USE orders;
go

IF OBJECT_ID(N'dbo.customerCart', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.customerCart (
        customerId  INT NOT NULL,
        productId   INT NOT NULL,
        quantity    INT NOT NULL,
        CONSTRAINT PK_customerCart PRIMARY KEY (customerId, productId),
        CONSTRAINT CK_customerCart_quantity CHECK (quantity > 0),
        CONSTRAINT FK_customerCart_customer FOREIGN KEY (customerId)
            REFERENCES dbo.customer(customerId) ON DELETE CASCADE,
        CONSTRAINT FK_customerCart_product FOREIGN KEY (productId)
            REFERENCES dbo.product(productId) ON DELETE CASCADE
    );
END;
go
