-- ============================================================================
-- Personal Expense Analytics and Spending Insights Platform
-- Database Schema (MySQL 8.0+)
-- ============================================================================
-- Purpose:
--   Normalized relational schema for storing personal expense transactions
--   in Indian Rupees (INR) with referential integrity, domain constraints,
--   and analytics-oriented indexes.
-- ============================================================================

-- 1. Create and select the target database
CREATE DATABASE IF NOT EXISTS expense_analytics
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE expense_analytics;

-- ----------------------------------------------------------------------------
-- 2. Reference Table: categories
--    Normalizes allowed expense categories and supports Essential vs.
--    Discretionary spending analytics.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS categories (
    category_name VARCHAR(50) NOT NULL,
    category_type ENUM('Essential', 'Discretionary') NOT NULL DEFAULT 'Discretionary',
    description   VARCHAR(255) NULL,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_categories PRIMARY KEY (category_name),
    CONSTRAINT chk_categories_name_nonempty CHECK (CHAR_LENGTH(TRIM(category_name)) > 0)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- 3. Reference Table: payment_methods
--    Normalizes supported payment instruments (UPI, Cash, Credit/Debit Card)
--    and flags digital vs. cash transactions.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS payment_methods (
    method_name VARCHAR(50) NOT NULL,
    is_digital  BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_payment_methods PRIMARY KEY (method_name),
    CONSTRAINT chk_payment_methods_name_nonempty CHECK (CHAR_LENGTH(TRIM(method_name)) > 0)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- 4. Core Fact Table: expenses
--    Stores individual personal expense transactions with DECIMAL precision
--    for INR monetary amounts, strict positive checks, foreign keys to
--    lookup tables, and composite indexes for time-series & category queries.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS expenses (
    transaction_id VARCHAR(32)    NOT NULL,
    date           DATE           NOT NULL,
    category       VARCHAR(50)    NOT NULL,
    description    VARCHAR(255)   NOT NULL,
    payment_method VARCHAR(50)    NOT NULL,
    amount         DECIMAL(12, 2) NOT NULL,
    merchant       VARCHAR(120)   NOT NULL,
    created_at     TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at     TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

    -- Primary Key
    CONSTRAINT pk_expenses PRIMARY KEY (transaction_id),

    -- Domain & Data Quality Constraints
    CONSTRAINT chk_expenses_amount_positive CHECK (amount > 0),
    CONSTRAINT chk_expenses_txn_id_nonempty CHECK (CHAR_LENGTH(TRIM(transaction_id)) > 0),
    CONSTRAINT chk_expenses_desc_nonempty   CHECK (CHAR_LENGTH(TRIM(description)) > 0),
    CONSTRAINT chk_expenses_merch_nonempty  CHECK (CHAR_LENGTH(TRIM(merchant)) > 0),

    -- Foreign Key Relationships
    CONSTRAINT fk_expenses_category
        FOREIGN KEY (category)
        REFERENCES categories (category_name)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,

    CONSTRAINT fk_expenses_payment_method
        FOREIGN KEY (payment_method)
        REFERENCES payment_methods (method_name)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,

    -- Analytics & Query Performance Indexes
    INDEX idx_expenses_date (date),
    INDEX idx_expenses_category_date (category, date),
    INDEX idx_expenses_payment_method (payment_method),
    INDEX idx_expenses_merchant (merchant),
    INDEX idx_expenses_date_amount (date, amount)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- 5. Seed Reference Data
--    Idempotent inserts for standard categories and payment methods.
-- ----------------------------------------------------------------------------
INSERT IGNORE INTO categories (category_name, category_type, description) VALUES
    ('Food',          'Essential',     'Meals, dining out, coffee, and food delivery'),
    ('Groceries',     'Essential',     'Supermarket, vegetables, dairy, and household staples'),
    ('Travel',        'Essential',     'Daily commute, fuel, cabs, trains, and flights'),
    ('Bills',         'Essential',     'Rent, electricity, broadband, mobile, water, and gas'),
    ('Healthcare',    'Essential',     'Pharmacy, doctor consultations, and diagnostics'),
    ('Education',     'Essential',     'Courses, books, certifications, and study tools'),
    ('Shopping',      'Discretionary', 'Apparel, electronics, home goods, and personal care'),
    ('Entertainment', 'Discretionary', 'Movies, OTT subscriptions, events, and gaming');

INSERT IGNORE INTO payment_methods (method_name, is_digital) VALUES
    ('UPI',         TRUE),
    ('Credit Card', TRUE),
    ('Debit Card',  TRUE),
    ('Cash',        FALSE);
