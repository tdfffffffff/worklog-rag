IF NOT EXISTS (
    SELECT * FROM sysobjects WHERE name='InternActivities' AND xtype='U'
)
CREATE TABLE InternActivities (
    id             INT IDENTITY PRIMARY KEY,
    activity_date  DATE         NOT NULL,
    activity_type  NVARCHAR(64),
    description    NVARCHAR(1024),
    duration_min   INT          DEFAULT 0,
    created_at     DATETIME     DEFAULT GETUTCDATE()
)
