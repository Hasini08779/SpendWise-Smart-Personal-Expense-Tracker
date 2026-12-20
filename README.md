# SpendWise – Smart Personal Expense Tracker

**Intern ID:** CIS1306
**Full Name:** Darsi Hasini
**No. of Weeks:** 4 Weeks
**Project Name:** Personal expense tracker 
**Internship:** CODTECH IT Solutions, Data Analytics

SpendWise is a personal expense analytics and budgeting application for recording transactions, reviewing spending patterns, managing category budgets, and surfacing actionable financial insights.

## Project Overview

SpendWise provides two complementary application interfaces backed by the same MySQL database:

- **Flask dashboard:** Account registration and login, responsive HTML/CSS/JavaScript pages, expense CRUD, monthly budgets, budget alerts, CSV export, Light/Dark themes, and dashboard navigation.
- **Streamlit analytics dashboard:** Interactive expense analytics, category and payment visualizations, monthly trends, essential-versus-discretionary analysis, and filtered reporting.

The data layer uses MySQL with user-scoped expense and budget records. Python modules handle authentication, database access, analytics, data cleaning, data generation/loading, budget calculations, expense CRUD, and insights.

## Technology Stack

### Core Language

- **Python** – Application logic, authentication, analytics, database operations, data processing, and web routes.

### Web Applications

- **Flask** – Main account-authenticated dashboard, expense and budget CRUD, CSV export, sessions, CSRF protection, and server-rendered templates.
- **Streamlit** – Interactive analytics dashboard and user interface.
- **HTML** – Jinja-rendered Flask templates.
- **CSS** – Responsive layouts, Pink-Mauve Light/Dark themes, dashboard components, and authentication styling.
- **JavaScript** – Theme persistence and switching, navigation controls, forms, notifications, and dashboard interactions.

### Data and Visualization

- **Pandas** – DataFrames and tabular data processing across analytics, cleaning, loading, budgets, and dashboard data.
- **NumPy** – Numeric sampling, clipping, finite-value checks, and statistical calculations.
- **Plotly** – Interactive Streamlit charts including category bars, monthly trends, payment breakdowns, and essential-versus-discretionary visualizations.

### Database and Security

- **MySQL** – Persistent storage for users, expenses, categories, payment methods, and budgets.
- **mysql-connector-python** – Python database connectivity and parameterized MySQL operations.
- **bcrypt** – Secure password hashing and verification.

### Testing

- **Pytest** – Flask route, dashboard rendering, database-query consumption, and automated test coverage.

## Main Features

- User registration, login, logout, password validation, and bcrypt password storage
- User-scoped expense add, edit, delete, search, filtering, and listing
- Monthly category budget creation, editing, deletion, utilization, and alerts
- Overview cards for expense insights, financial health, total spending, and recent activity
- Spending Overview, Monthly Trend, category distributions, and weekly comparisons
- Streamlit analytics for overall summary, category spending, payment methods, top expenses, monthly trends, and essential-versus-discretionary spending
- CSV export of account expense history
- Shared Light/Dark theme preference persisted across Flask and Streamlit-compatible dashboard pages
- Responsive HTML/CSS layouts for desktop and mobile

## Database

The MySQL schema includes:

- `users`
- `expenses`
- `categories`
- `payment_methods`
- `budgets`

Schema and migration files are located in the `database/` directory. Expense and budget records are scoped to the authenticated user.

## Running the Project

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Start the Flask dashboard:

```bash
python flask_app.py
```

Start the Streamlit analytics dashboard:

```bash
streamlit run app.py
```

Configure MySQL through the environment variables documented in `modules/database.py`, including `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, and `DB_NAME`.

## Testing

Run the automated tests with:

```bash
python -m pytest -q
```

## Dataset

Both expense datasets are included in the repository:

- `data/expenses.csv` – Original expense dataset.
- `data/cleaned_expenses.csv` – Cleaned expense dataset used for processed expense data and analytics workflows.
