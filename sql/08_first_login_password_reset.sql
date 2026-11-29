-- Add first-login temporary-password support to existing installations.
ALTER TABLE APP_USERS
    ADD COLUMN IF NOT EXISTS PASSWORD_RESET_REQUIRED BOOLEAN NOT NULL DEFAULT FALSE;
