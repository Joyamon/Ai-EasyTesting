# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

EasyTesting is an API & UI automation testing platform built with Django 4.2 + DRF + SQLite + Bootstrap, integrating LLM (Qwen/DeepSeek) for AI test case generation, Celery for async execution, and Playwright for UI automation. Chinese-language project (models/views/comments are in Chinese).

## Commands

```bash
# Setup
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # then configure DASHSCOPE_API_KEY

# Database
python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser

# Run server
python manage.py runserver

# Celery (required for async test execution & scheduled tasks)
celery -A EasyTesting worker -l info
celery -A EasyTesting beat -l info

# Run tests
python manage.py test generator.tests
python manage.py test test_manager.tests

# Static files
python manage.py collectstatic

# Management commands (clean orphaned Celery Beat tasks)
python manage.py sync_scheduled_tasks --dry-run

# Docker deployment
docker compose up -d
```

## Architecture

### Django Apps

**`EasyTesting/`** — Project config (settings.py, celery.py, urls.py, wsgi.py, asgi.py)
- Settings load from `.env` via `python-dotenv`
- Celery config: Redis broker/backend, auto-discovers tasks in `test_manager.tasks`
- Celery Beat: database-backed scheduler (`django_celery_beat`)

**`test_manager/`** — Core test management app
- **`model/`** — All Django models split across files:
  - `models.py` — Core entities: Project, Environment, TestCase, TestSuite, TestSuiteCase, TestRun, TestResult, TestSuiteRun, TestReport, Notification
  - `ui_models.py` — UI test models (Playwright-based)
  - `schedule.py` — ScheduledTask, TaskExecutionLog
  - `db_models.py` — DB connection management
  - `email.py` — EmailConfig
  - `mockdata.py` — MockData
  - `visitor.py` — VisitorLog
- **`views/`** — View modules split by domain:
  - `views.py` — Main CRUD (project/env/case/suite/run/report)
  - `auth_views.py` — Registration, profile
  - `ui_views.py` / `ui_suite_views.py` — UI automation views
  - `debug_views.py` — Task/queue monitoring dashboards
  - `scheduled_views.py` — Schedule management
  - `tools_views.py` — DB connection tools
  - `mockdata_views.py` — Test data generation
  - `email_views.py` — Email config management
  - `domain_views.py` — Website domain checker
  - `file_views.py` — File upload
  - `tester_views.py` — Tester user management
  - `visitor_views.py` — Visitor logs
  - `common.py` — Pagination utility
  - `execute_python.py` — Python code execution sandbox
- **`api/`** — DRF REST API (viewsets, serializers, URL routes under `/api/`)
- **`utils/`** — Utility modules:
  - `httprunner_executor.py` — API test execution (HTTPRunner-based)
  - `chart.py` — Dashboard chart data
  - `export.py` — Test case export
  - `notification.py` — Notifications
  - `gen_data.py`, `randomuse.py` — Test data generation helpers
  - `db.py` — Database utilities
  - `check_url.py` — URL validation
  - `record.py` — Record keeping
- **`automation/`** — UI automation (Playwright):
  - `drivers/playwright_driver.py` — Browser driver
  - `executors/ui_executors.py` — UI test executor
  - `locators/element_locator.py` — Element locator
- **`tasks.py`** — Celery async tasks (test execution, notifications, scheduled task management)
- **`async_executor.py`** — Async test case/suite execution orchestration
- **`scheduler.py`** — TaskScheduler for managing periodic tasks
- **`middleware.py`** — Visitor tracking middleware
- **`signals.py`** — Django signals
- **`email_backends.py`** — Custom SMTP email backend

**`generator/`** — AI test case generation app
- **`models.py`** — Requirement, TestCase (functional/AI-generated), MCPServerConfig, MCPToolCallLog
- **`views.py`** — MCP management, project/requirement/case CRUD, generate pipeline, export
- **`llm_service.py`** — LLM integration (Qwen via dashscope SDK, DeepSeek via OpenAI-compatible API)
- **`rule_engine.py`** — Template-based rule engine (regex/patterns for common fields like phone/email)
- **`mcp_service.py`** — MCP tool calling service
- **`attachment_parser.py`** — Parse Word/PDF/Markdown/Excel/XMind attachments
- **`export_utils.py`** — Export to Excel/Markdown

### Key Data Flow

1. **API Test Execution**: TestCase → HTTPRunner executor → TestResult/TestRun
2. **UI Test Execution**: UITestCase → Playwright driver → UITestResult
3. **AI Case Generation**: Requirement → [Rule Engine | LLM | Hybrid] → Generator TestCase → Export
4. **Async Execution**: User action → Celery task → async_executor → TestRun/TestResult
5. **Scheduled Tasks**: Celery Beat (django-celery-beat DB scheduler) → PeriodicTask → ScheduledTask → execute test suites

### URL Structure

- `/` — UI views via `test_manager/urls/ui_urls.py`
- `/admin/` — Django admin (simpleui themed)
- `/api/` — DRF REST API
- `/llm/` — Generator app (MCP, AI case generation)
- Various CRUD paths for projects, environments, cases, suites, runs, reports

### Key Configuration (.env)

See `.env.example` for all options. Required: `DASHSCOPE_API_KEY` for LLM features. Optional: `DEEPSEEK_API_KEY` for DeepSeek model support, email SMTP settings, Celery Redis config.
