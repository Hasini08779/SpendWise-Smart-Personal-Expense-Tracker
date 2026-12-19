-- ============================================================================
-- Personal Expense Analytics and Spending Insights Platform
-- Expense Ownership Migration (MySQL 8.4)
-- ============================================================================
-- Purpose:
--   Links every record in `expenses` to a registered user in `users` via
--   `user_id` without deleting or overwriting existing expense records.
--   Existing seeded records are assigned to the primary user (`user_id = 1`).
-- ============================================================================

USE expense_analytics;

ALTER TABLE expenses
    ADD COLUMN user_id INT UNSIGNED NOT NULL DEFAULT 1 AFTER transaction_id,
    ADD CONSTRAINT fk_expenses_user
        FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    ADD INDEX idx_expenses_user_date (user_id, date),
    ADD INDEX idx_expenses_user_category (user_id, category);
