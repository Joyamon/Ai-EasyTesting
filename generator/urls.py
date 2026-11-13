from django.urls import path
from . import views

urlpatterns = [
    # 技能库
    path('skills/', views.skill_list, name='skill_list'),
    path('skills/upload/', views.skill_upload, name='skill_upload'),
    path('skills/<int:skill_id>/toggle/', views.skill_toggle, name='skill_toggle'),
    path('skills/<int:skill_id>/delete/', views.skill_delete, name='skill_delete'),

    # 模型配置
    path('configs/', views.llm_config_list, name='llm_config_list'),
    path('configs/create/', views.llm_config_create, name='llm_config_create'),
    path('configs/<int:config_id>/edit/', views.llm_config_edit, name='llm_config_edit'),
    path('configs/<int:config_id>/toggle/', views.llm_config_toggle, name='llm_config_toggle'),
    path('configs/<int:config_id>/default/', views.llm_config_set_default, name='llm_config_set_default'),
    path('configs/<int:config_id>/fetch-models/', views.llm_config_fetch_models, name='llm_config_fetch_models'),
    path('configs/<int:config_id>/test/', views.llm_config_test, name='llm_config_test'),
    path('configs/<int:config_id>/delete/', views.llm_config_delete, name='llm_config_delete'),

    # 首页
    path('index', views.index, name='index'),

    # MCP 管理
    path('mcp/', views.mcp_server_list, name='mcp_server_list'),
    path('mcp/create/', views.mcp_server_create, name='mcp_server_create'),
    path('mcp/<int:server_id>/', views.mcp_server_detail, name='mcp_server_detail'),
    path('mcp/<int:server_id>/edit/', views.mcp_server_edit, name='mcp_server_edit'),
    path('mcp/<int:server_id>/delete/', views.mcp_server_delete, name='mcp_server_delete'),
    path('mcp/<int:server_id>/test/', views.mcp_server_test, name='mcp_server_test'),
    path('mcp/<int:server_id>/tools/', views.mcp_server_tools, name='mcp_server_tools'),
    path('mcp/<int:server_id>/call/', views.mcp_server_call_tool, name='mcp_server_call_tool'),

    # 项目管理
    path('llm_projects/', views.project_list, name='llm_project_list'),
    path('llm_projects/create/', views.project_create, name='llm_project_create'),
    path('llm_projects/<int:project_id>/', views.project_detail, name='llm_project_detail'),
    path('llm_projects/<int:project_id>/edit/', views.project_edit, name='llm_project_edit'),
    path('llm_projects/<int:project_id>/delete/', views.project_delete, name='llm_project_delete'),

    # 需求管理
    path('projects/<int:project_id>/requirements/create/', views.requirement_create, name='requirement_create'),
    path('requirements/<int:req_id>/', views.requirement_detail, name='requirement_detail'),
    path('requirements/<int:req_id>/edit/', views.requirement_edit, name='requirement_edit'),
    path('requirements/<int:req_id>/delete/', views.requirement_delete, name='requirement_delete'),

    # 生成流水线
    path('requirements/<int:req_id>/generate/', views.generate_cases, name='generate_cases'),
    path(
        'requirements/<int:req_id>/generation-status/',
        views.generation_status,
        name='generation_status',
    ),

    # 测试用例管理
    path('requirements/<int:req_id>/cases/create/', views.case_create, name='case_create'),
    path('cases/<int:case_id>/edit/', views.case_edit, name='case_edit'),
    path('cases/<int:case_id>/delete/', views.case_delete, name='case_delete'),

    # 导出
    path('requirements/<int:req_id>/export/excel/', views.export_excel_view, name='export_excel'),
    path('requirements/<int:req_id>/export/markdown/', views.export_markdown_view, name='export_markdown'),

    # 附件解析（AJAX）
    path('attachment/parse/', views.parse_attachment_view, name='parse_attachment'),
]
