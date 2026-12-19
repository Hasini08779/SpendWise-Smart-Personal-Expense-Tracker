-- ============================================================================
-- Personal Expense Analytics and Spending Insights Platform
-- User Authentication Schema Migration (MySQL 8.4)
-- ============================================================================
-- Purpose:
--   Adds the `users` table to the existing `expense_analytics` database for
--   secure user registration and authentication using bcrypt password hashes.
-- ============================================================================

USE expense_analytics;

CREATE TABLE IF NOT EXISTS users (
    user_id       INT UNSIGNED NOT NULL AUTO_INCREMENT,
    name          VARCHAR(100) NOT NULL,
    email         VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Primary Key & Unique Email Constraint
    CONSTRAINT pk_users PRIMARY KEY (user_id),
    CONSTRAINT uq_users_email UNIQUE (email),

    -- Basic Non-Empty Validation Constraints
    CONSTRAINT chk_users_name_nonempty CHECK (CHAR_LENGTH(TRIM(name)) > 0),
    CONSTRAINT chk_users_email_nonempty CHECK (CHAR_LENGTH(TRIM(email)) > 0),
    CONSTRAINT chk_users_password_hash_nonempty CHECK (CHAR_LENGTH(TRIM(password_hash)) > 0)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci;
