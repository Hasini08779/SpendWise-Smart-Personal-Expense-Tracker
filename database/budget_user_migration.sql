-- ============================================================================
-- Personal Expense Analytics and Spending Insights Platform
-- Budget Ownership Migration (MySQL 8.4)
-- ============================================================================
-- Purpose:
--   Links every record in `budgets` to a registered user in `users` via
--   `user_id`, preserves existing budget rows (assigned to `user_id = 1`),
--   and updates uniqueness to `(user_id, category, budget_month, budget_year)`
--   so each user maintains independent monthly category budgets.
-- ============================================================================

USE expense_analytics;

ALTER TABLE budgets
    ADD COLUMN user_id INT UNSIGNED NOT NULL DEFAULT 1 AFTER budget_id,
    ADD INDEX idx_budgets_category (category),
    DROP INDEX uq_budgets_category_month_year,
    ADD CONSTRAINT uq_budgets_user_category_month_year
        UNIQUE (user_id, category, budget_month, budget_year),
    ADD CONSTRAINT fk_budgets_user
        FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    ADD INDEX idx_budgets_user_year_month (user_id, budget_year, budget_month);
