-- ============================================================================
-- Personal Expense Analytics and Spending Insights Platform
-- Monthly Budget Schema Migration (MySQL 8.4)
-- ============================================================================
-- Purpose:
--   Adds the `budgets` table to the existing `expense_analytics` database
--   for tracking monthly category-level spending limits and utilization alerts.
-- ============================================================================

USE expense_analytics;

CREATE TABLE IF NOT EXISTS budgets (
    budget_id     INT UNSIGNED     NOT NULL AUTO_INCREMENT,
    category      VARCHAR(50)      NOT NULL,
    budget_month  TINYINT UNSIGNED NOT NULL,
    budget_year   SMALLINT UNSIGNED NOT NULL,
    budget_amount DECIMAL(12, 2)   NOT NULL,
    created_at    TIMESTAMP        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

    -- Primary Key
    CONSTRAINT pk_budgets PRIMARY KEY (budget_id),

    -- Prevent duplicate budgets for the same category, month, and year
    CONSTRAINT uq_budgets_category_month_year UNIQUE (category, budget_month, budget_year),

    -- Domain & Validation Constraints
    CONSTRAINT chk_budgets_month_range     CHECK (budget_month BETWEEN 1 AND 12),
    CONSTRAINT chk_budgets_year_range      CHECK (budget_year BETWEEN 2000 AND 2100),
    CONSTRAINT chk_budgets_amount_positive CHECK (budget_amount > 0),

    -- Foreign Key Relationship
    CONSTRAINT fk_budgets_category
        FOREIGN KEY (category)
        REFERENCES categories (category_name)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,

    -- Query Performance Index
    INDEX idx_budgets_year_month (budget_year, budget_month)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci;
