# Ai-EasyTesting

<p align="center">
  <img src="static/svg/orbit-mark.png" alt="Ai-EasyTesting" width="160">
</p>

> 基于 [EasyTesting](https://gitee.com/joyamon/easy-testing) 演化的 AI 测试平台。完整保留原平台全部能力，新增多 Agent 编排、证据三态判定、用例契约化、质量门禁、失败聚类与自愈建议、MCP Server。详见 [AI 平台使用说明](docs/AI_PLATFORM.md)。

EasyTesting 是一款基于 Django、DRF、SQLite、Bootstrap、HTTPRunner 和 Playwright 构建的api与UI自动化测试平台。平台已集成大模型（LLM）能力，可根据用户需求智能生成功能测试用例，并支持灵活的编辑功能（包括修改和手动新增）。生成的用例可导出为 Excel 格式。平台支持异步执行测试用例与测试套件，提供接口调试、用例管理、自动化执行、测试报告查看、测试数据生成、定时任务调度与监控等全方位功能。界面设计简约美观，操作流畅、易于上手，致力于为测试团队打造高效、轻量、开源的自动化测试解决方案。
## **`特别提醒，本次版本（v2.2.0）更新集成了AI 大模型能力，python版本需要3.10以上，建议使用python 3.12版本。带来的不便望请谅解`**
## 推荐版本

推荐使用Python 3.10以上版本，这里推荐Python 3.12

```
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
django-cors-headers==4.3.1
xlwt==1.3.0
DBUtils==3.1.2
PyMySQL==1.1.2
pandas==2.3.3
playwright==1.58.0
django-filter==25.1
openpyxl==3.1.5
# 基础依赖
python-dotenv>=1.0.0     # 环境变量加载

# LLM 支持
dashscope>=1.20.0       # 通义千问 SDK
pymupdf>=1.23.0         # PDF 解析
python-docx>=1.0.0      # Word 文档解析
```

## 功能特点

1. **接口测试全流程管理**
    支持项目、环境、接口用例、测试套件、测试运行、测试结果和测试报告的完整闭环管理。
2. **AI 自动生成测试用例**
   集成 LLM 能力，可根据需求文本或附件内容自动生成功能测试用例，支持规则生成、LLM 生成和混合生成。
3. **需求到用例的结构化流程**
   AI 助理模块支持“新建项目 → 录入需求 → 自动生成用例 → 编辑优化 → 导出 Excel/Markdown”的完整链路。
4. **附件解析能力**
   支持从 Word、PDF、Markdown、文本、Excel、XMind 等需求附件中提取内容，辅助生成测试用例。
5. **MCP 工具集成**
   提供 MCP 服务配置、工具列表读取、工具调用、调用结果展示和调用记录管理，便于连接外部 AI/工具服务。
6. **接口自动化执行**
   基于 HTTPRunner/自研执行逻辑支持接口请求、断言校验、响应结果记录、失败状态追踪等能力。
7. **参数提取与上下游传递**
   支持通过 JSONPath 从响应中提取参数并保存到环境变量，后续接口可直接引用，实现接口链路串联。
8. **UI 自动化测试**
   集成 Playwright，支持 UI 用例、UI 套件、执行记录、截图和运行结果管理。
9. **测试数据生成**
   提供 Mock/测试数据管理能力，可辅助构造接口测试数据。
10. **定时任务与异步执行**
   支持 Celery、Redis、Celery Beat，用于异步执行测试、定时调度任务和后台处理。
11. **测试报告与导出**
   支持查看测试报告，并可导出生成结果，例如 Excel、Markdown 等格式。
12. **平台化运维辅助**
   包含通知、访客记录、数据库连接工具、邮箱配置、域名检测等辅助管理能力。
13. **统一 Web 管理界面**
   基于 Django、DRF、Bootstrap 构建，提供较完整的后台式测试平台体验，适合测试团队集中管理自动化资产。
14. **分区式左侧导航**
   左侧菜单按「总览、测试资产、测试执行、报告与调度、AI 与工具、系统」6 个分区组织；仅展开当前页面所属分区，测试执行分区以 API / UI 两列并排展示；侧边栏收起后保留图标栏与悬浮菜单，移动端自动切换为抽屉。
15. **API 用例快速填写**
   新增 API 用例时支持 cURL 导入、试运行反推断言/提取、AI 补全三种方式带出请求头、请求体、参数提取与断言，均只填表单、追加去重写入，由人工确认后保存。

## AI 测试平台能力（v1.0.0 新增）

在原有 EasyTesting 底座之上新增 `ai_platform` 应用，遵循「**AI 生成/诊断、代码确定性执行、证据负责门禁**」的设计原则：

| 能力 | 说明 | 主要入口 |
|---|---|---|
| 用例契约化 | 标准 YAML 契约（`ai-easytesting/v1`），可导入导出、入 Git 评审，与需求双向追溯 | `/api/ai/contracts/` |
| 零 LLM 确定性回放 | CI 回放只执行结构化步骤与断言，绝不调用大模型；未支持动作明确返回 `unknown` | `POST /api/ai/contracts/<id>/replay/` |
| 证据三态判定 | 严格 `pass / fail / unknown`，证据不足禁止静默通过 | `ai_platform/evidence.py` |
| 多 Agent 编排 | Generator / Planner / Analyzer / Healer / Optimizer，复用现有 LLM 配置 | `POST /api/ai/agents/run/` |
| 质量门禁 | 通过率、P0 失败、不可判定率、证据完整度、覆盖率、Flaky 率；输出 JUnit XML | `/api/ai/gates/` |
| 失败聚类与自愈 | 稳定指纹聚类 + 根因归类；定位器按 XPath→Text→OCR→Image→LLM 降级，修复须实时校验与人工审批 | `/api/ai/clusters/`、`/api/ai/healing/` |
| MCP Server | 向编码 Agent 暴露 7 个工具，支持 stdio 与 HTTP JSON-RPC | `python manage.py ai_mcp_server`、`/api/ai/mcp/` |

快速体验：

```bash
python manage.py migrate
python manage.py test ai_platform      # 29 项行为与 API 测试
python manage.py ai_mcp_server         # stdio MCP 服务
```

详细契约格式、API 列表与 CI 集成见 [docs/AI_PLATFORM.md](docs/AI_PLATFORM.md)。

## 在线体验
- 体验地址：
   - http://easytesting.top  
   - 访问有限制可直接使用下面ip访问
   - http://206.119.87.9
   - 账号：admin
   - 密码：admin123

## 快速开始

1. 拉取代码:

```
   git clone https://gitee.com/joyamon/easy-testing.git
```

2. 创建虚拟环境:
   ```
   python -m venv venv
   source venv/bin/activate 
   ```
3. 安装依赖:
   ```
   pip install -r requirements.txt
   ```
4. 复制配置文件:
   ```
   # windows
   copy .env.example .env
   # linux
   cp .env.example .env
   
   配置qwen api-key：
   DASHSCOPE_API_KEY = sk-xxxx # 必填，替换为你的api key

   可选：自定义系统名称与版本（默认 EasyTesting；修改后需重启服务，页面标题、导航、页脚、邮件等全站生效）：
   APP_NAME = EasyTesting
   VERSION = v2.2.1
   ```
5. 生成迁移文件并迁移数据库:
   ```
   python manage.py makemigrations
   python manage.py migrate
   ```
6. 创建管理员:
   ```
   python manage.py createsuperuser
   ```
7. 启动服务器:
   ```
   python manage.py runserver
   ```
8. 启动work和beat
   ```
   # windows 
   celery -A EasyTesting worker -l info  -P eventlet --pool=solo
   celery -A EasyTesting beat -l info
   # linux
   celery -A EasyTesting worker -l info
   celery -A EasyTesting beat -l info
   
   ```

## 使用

1. 点击 http://localhost:8000/ 访问
2. 使用账号密码登录
3. 左侧菜单按「总览 / 测试资产 / 测试执行 / 报告与调度 / AI 与工具 / 系统」6 个分区组织，访问页面时自动展开并高亮所属分区
4. 创建项目、环境、测试用例和测试套件
5. 执行测试用例并查看结果

## API 用例快速填写

新增 API 用例时，「请求」区顶部提供三种减少手工录入的方式，都只填充表单、不自动保存，最终由你确认后提交；写回均为**追加去重**，不会覆盖已有断言或提取参数。

| 方式 | 操作 | 效果 |
|---|---|---|
| cURL 导入 | 粘贴抓包得到的 cURL →「解析并填入」 | 回填方法、URL、请求头、请求体；绝对 URL 只保留路径与查询参数，由项目 `base_url` 拼接 |
| 试运行反推 | 选择环境 → 确认发送 → 在响应字段树上勾选字段 | 真实请求一次，从响应生成 `eq` / `contains` 断言与 JSONPath 提取参数，可一键把响应状态码设为期望值 |
| AI 补全 | 打开「AI 补全」→ 生成 → 预览勾选 | 基于当前请求信息与可选响应样例生成断言、提取参数与用例描述 |

- 试运行仅对开启「允许调试请求」的环境可用（在环境表单中勾选），发送前会二次确认并展示方法与完整 URL；超时 15s，响应体超过 512KB 自动截断，结果不落库。
- 未配置大模型时 AI 补全不可用，需先在「AI 模型配置」中设置。
- cURL 中的文件上传、客户端证书、`-k` / `--compressed` 等参数暂不支持，导入时会给出提示但不影响其余字段填充。

## AI生成功能测试用例使用流程

```
前置条件:
1.需要先在技能库上传skill(生成测试用例的skill)
2.需要在模型配置中配置好大模型
新建项目  →  录入需求  →  自动生成用例  →  编辑优化  →  导出 Excel
```

1. **新建项目**：首页点击「新建项目」，填写项目名称与描述
2. **录入需求**：进入项目详情，点击「添加需求」，填写需求标题和详细描述
3. **生成用例**：进入需求详情，选择生成模式（规则/LLM/混合），点击「生成测试用例」
4. **编辑优化**：对生成的用例进行手动调整（步骤、预期结果、优先级、状态）
5. **导出**：在需求详情页点击「导出 Excel」

---
## 效果截图
<img src="static/pic/仪表盘.png" width="300" />
<img src="static/pic/左侧菜单.png" width="300" />
<img src="static/pic/左侧菜单-收起.png" width="300" />
<img src="static/pic/测试用例.png" width="300" />
<img src="static/pic/UI测试用例.png" width="300" />
<img src="static/pic/自动生成测试用例.png" width="300" />
<img src="static/pic/定时任务.png" width="300" />



### 赞赏费用全部用来买服务器维护项目

<img src="static/pic/pay.jpg" width="300" />

### 交流群

<img src="static/pic/wechat.jpg" width="300"  /> 
<img src="static/pic/chat.jpg" width="300"  />

- 群二维码过期无法访问，请添加个人微信，博主可拉进群，添加时备注：gitee，欢迎大家一起交流

## 贡献伙伴

非常感谢以下小伙伴的贡献

- [jinpeng_zhang](https://gitee.com/jinpeng_zhang)

   <img src="https://foruda.gitee.com/avatar/1749719940805397104/7589136_jinpeng_zhang_1749719940.png" width="80"/>

- [JunLeiWang_admin](https://gitee.com/JunLeiWang_admin)
  
   <img src="https://gitee.com/assets/no_portrait.png" width="80"/>

## License

本项目根据MIT许可证获得许可

## 致谢

- [Django](https://www.djangoproject.com/)
- [Django REST framework](https://www.django-rest-framework.org/)
- [SQLite](https://www.sqlite.org/index.html)
- [Bootstrap](https://getbootstrap.com/)
- [HTTPRunner](https://httprunner.com/)
- [Django-SimpleUI](https://github.com/xui2013/django-simpleui)
- [playwright](https://playwright.dev/)
- [Faker](https://faker.readthedocs.io/en/master/)
- [WorkBuddy](https://www.codebuddy.cn/)