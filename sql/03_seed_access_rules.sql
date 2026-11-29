-- Starting roles and page permissions. Re-running resets them to these values.

TRUNCATE TABLE APP_ROLES;
INSERT INTO APP_ROLES (ROLE_NAME, DESCRIPTION, ROW_SCOPE) VALUES
    ('LEADERSHIP', 'Executive view, summary only', 'ALL'),
    ('ANALYST',    'Detailed read-only analysis', 'ALL'),
    ('OPERATOR',   'Maintains own data',          'OWN'),
    ('ADMIN',      'Full access and user management', 'ALL');

TRUNCATE TABLE ROLE_PAGE_ACCESS;
INSERT INTO ROLE_PAGE_ACCESS (ROLE_NAME, PAGE_NAME) VALUES
    ('LEADERSHIP', 'Executive'),
    ('ANALYST',    'Executive'),
    ('ANALYST',    'Analysis'),
    ('ANALYST',    'Data'),
    ('OPERATOR',   'Data'),
    ('ADMIN',      'Executive'),
    ('ADMIN',      'Analysis'),
    ('ADMIN',      'Data'),
    ('ADMIN',      'Admin');

DELETE FROM ROLE_DATASET_ACCESS WHERE ROLE_NAME = 'DEVELOPER';
DELETE FROM ROLE_COLUMN_ACCESS WHERE ROLE_NAME = 'DEVELOPER';