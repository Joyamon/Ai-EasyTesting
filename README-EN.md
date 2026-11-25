# EasyTesting

<p align="center">
  <img src="static/svg/orbit-mark.png" alt="EasyTesting" width="160">
</p>

EasyTesting is an API and UI automation testing platform built with Django, Django REST Framework, SQLite, Bootstrap, HTTPRunner, and Playwright. It integrates LLM capabilities to generate functional test cases from requirement descriptions, supports manual editing and creation, and can export generated cases to Excel . The platform covers API debugging, test case management, automation execution, test reports, test data generation, scheduled task execution, and monitoring in a lightweight web interface.

## Notice

**Version v2.2.0 integrates AI/LLM capabilities. Python 3.10 or later is required, and Python 3.12 is recommended.**

## Recommended Environment

Python 3.10+ is required. Python 3.12 is recommended.

```txt
cryptography==43.0.0
Django==4.2.11
djangorestframework==3.15.2
jsonpath-ng==1.7.0
pydantic>=2.0.0
django-simpleui==2025.5.17
Faker==37.3.0
django-cors-headers==4.3.1
requests>=2.32.5
Pillow==10.1.0
celery==5.3.4
redis==6.4.0
croniter==2.0.1
django-celery-beat==2.5.0
xlwt==1.3.0
DBUtils==3.1.2
PyMySQL==1.1.2
pandas==2.3.3
playwright==1.58.0
django-filter==25.1
openpyxl==3.1.5

# Basic utilities
python-dotenv>=1.0.0

# LLM support
dashscope>=1.20.0
pymupdf>=1.23.0
python-docx>=1.0.0
```

## Features

1. **End-to-end API testing management**
   Manage projects, environments, API test cases, test suites, test runs, test results, and reports in one workflow.

2. **AI-generated functional test cases**
   Generate test cases from requirement text or attachments with rule-based generation, LLM generation, or hybrid generation.

3. **Structured requirement-to-case workflow**
   The AI assistant module supports: create project -> enter requirements -> generate cases -> edit and optimize -> export Excel/Markdown.

4. **Attachment parsing**
   Extract requirement content from Word, PDF, Markdown, text, Excel, and XMind files to assist test case generation.

5. **MCP tool integration**
   Configure MCP services, list available tools, call tools, view call results, and review call history for external AI/tool integrations.

6. **API automation execution**
   Supports API requests, assertions, response recording, execution status tracking, and failure diagnostics through HTTPRunner and built-in execution logic.

7. **Parameter extraction and chained API calls**
   Extract values from responses through JSONPath and save them into environment variables for downstream requests.

8. **UI automation testing**
   Integrates Playwright for UI test cases, UI suites, execution records, screenshots, and result management.

9. **Test data generation**
   Provides mock/test data management to help build API testing data.

10. **Scheduled tasks and asynchronous execution**
    Uses Celery, Redis, and Celery Beat for asynchronous execution, scheduled test runs, and background processing.

11. **Reports and exports**
    View test reports and export generated cases or results to formats such as Excel and Markdown.

12. **Platform utilities**
    Includes notifications, visitor logs, database connection tools, email configuration, domain checking, and other operational utilities.

13. **Unified web management UI**
    Provides a Bootstrap-based web interface suitable for teams to manage testing assets centrally.

14. **Sectioned left navigation**
    The sidebar is organized into six sections: Overview, Test Assets, Test Execution, Reports & Scheduling, AI & Tools, and System. Only the section for the current page expands, API and UI items sit side by side under Test Execution, and the collapsed rail keeps a flyout menu while mobile uses a drawer.

15. **Quick fill for API test cases**
    When creating an API test case, import a cURL command, reverse-derive assertions and extractions from a trial run, or let the LLM suggest them. All three only prefill the form, append with de-duplication, and leave saving to the user.

## Quick Start

1. Clone the repository:

```bash
git clone https://gitee.com/JunLeiWang_admin/easy-testing.git
```

2. Create and activate a virtual environment:

```bash
python -m venv venv

# Linux/macOS
source venv/bin/activate

# Windows
venv\Scripts\activate
```

3. Install dependencies:

```bash
pip install -r requirements.txt
```

4. Copy the environment file:

```bash
# Windows
copy .env.example .env

# Linux/macOS
cp .env.example .env
```

Configure the Qwen API key in `.env`:

```env
DASHSCOPE_API_KEY=sk-xxxx
```

Optionally customize the system name and version (defaults to EasyTesting; restart the service afterwards — applies to page titles, navigation, footer, emails and more):

```env
APP_NAME=EasyTesting
VERSION=v2.2.1
```

5. Create and apply database migrations:

```bash
python manage.py makemigrations
python manage.py migrate
```

6. Create an administrator account:

```bash
python manage.py createsuperuser
```

7. Start the development server:

```bash
python manage.py runserver
```

8. Start Celery worker and beat:

```bash
# Windows
celery -A EasyTesting worker -l info -P eventlet --pool=solo
celery -A EasyTesting beat -l info

# Linux
celery -A EasyTesting worker -l info
celery -A EasyTesting beat -l info
```

## Usage

1. Open http://localhost:8000/
2. Log in with your account.
3. The left sidebar is grouped into six sections: Overview, Test Assets, Test Execution, Reports & Scheduling, AI & Tools, and System. The matching section expands and highlights automatically.
4. Create projects, environments, test cases, and test suites.
5. Execute test cases or test suites and review results.

## API Case Quick Fill

When creating an API test case, the top of the "Request" section offers three ways to reduce manual entry. They only prefill the form and never save automatically; you confirm and submit. All writes are **appended with de-duplication**, so existing assertions and extracted parameters are never overwritten.

| Method | How to use | What it does |
|---|---|---|
| cURL import | Paste a captured cURL command and click "Parse and fill" | Fills method, URL, request headers, and body. Absolute URLs keep only path and query, which are combined with the project `base_url` |
| Trial run reverse-derivation | Pick an environment, confirm the request, then tick fields in the response field tree | Sends one real request and derives `eq` / `contains` assertions plus JSONPath extracted parameters; the response status code can be set as the expected value in one click |
| AI fill | Open "AI fill", generate, then review and tick items | Generates assertions, extracted parameters, and a case description from the current request info plus an optional response sample |

- Trial runs are only available for environments with "Allow debug requests" enabled (a checkbox on the environment form). A second confirmation shows the method and full URL; the timeout is 15s, response bodies over 512KB are truncated, and nothing is persisted.
- AI fill requires a configured LLM in "AI model settings"; otherwise the button is unavailable.
- cURL file uploads, client certificates, `-k`, and `--compressed` are not supported yet. They produce a warning without blocking the remaining fields.

## AI Test Case Generation Workflow

```txt
Prerequisites:
1. Upload the skill (for generating test cases) to the skill library first.
2. Configure the large language model in the model settings.
Create project -> Enter requirements -> Generate cases -> Edit and optimize -> Export Excel
```

1. **Create a project**: Click "New Project" and enter the project name and description.
2. **Enter requirements**: Open the project detail page, click "Add Requirement", and provide the requirement title and details.
3. **Generate cases**: Open the requirement detail page, choose a generation mode (rule-based, LLM, or hybrid), and generate test cases.
4. **Edit and optimize**: Adjust generated cases manually, including steps, expected results, priority, and status.
5. **Export**: Export the generated cases as Excel from the requirement detail page.

## API Endpoints

The platform provides RESTful APIs for integration:

- `/api/projects/` - Manage projects
- `/api/environments/` - Manage environments
- `/api/test-cases/` - Manage test cases
- `/api/test-suites/` - Manage test suites
- `/api/test-runs/` - Manage test runs
- `/api/test-results/` - View test results

## Screenshots

<img src="static/pic/仪表盘.png" width="300" />
<img src="static/pic/左侧菜单.png" width="300" />
<img src="static/pic/左侧菜单-收起.png" width="300" />
<img src="static/pic/测试用例.png" width="300" />
<img src="static/pic/UI测试用例.png" width="300" />
<img src="static/pic/自动生成测试用例.png" width="300" />
<img src="static/pic/定时任务.png" width="300" />

## Support

If you find this project useful, you can support the author:

<img src="static/pic/pay.jpg" width="300" />

## Community

<img src="static/pic/wechat.jpg" width="300" />
<img src="static/pic/chat.jpg" width="300" />

If the group QR code expires, please add the author's WeChat account and mention `gitee` when requesting to join the group.

## Contributors

Thanks to the following contributors:

- [jinpeng_zhang](https://gitee.com/jinpeng_zhang)

  <img src="https://foruda.gitee.com/avatar/1749719940805397104/7589136_jinpeng_zhang_1749719940.png" width="80" />

## License

This project is licensed under the MIT License.

## Acknowledgements

- [Django](https://www.djangoproject.com/)
- [Django REST framework](https://www.django-rest-framework.org/)
- [SQLite](https://www.sqlite.org/index.html)
- [Bootstrap](https://getbootstrap.com/)
- [HTTPRunner](https://httprunner.com/)
- [Django-SimpleUI](https://github.com/xui2013/django-simpleui)
- [Playwright](https://playwright.dev/)
- [Faker](https://faker.readthedocs.io/en/master/)
- [WorkBuddy](https://www.codebuddy.cn/)
