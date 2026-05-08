from django.urls import path
from . import views

urlpatterns = [
    # 登录 / 登出
    # path('login/', views.login_view, name='login'),
    # path('logout/', views.logout_view, name='logout'),

    # 首页
    path('index', views.index, name='index'),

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

    # 测试用例管理
    path('requirements/<int:req_id>/cases/create/', views.case_create, name='case_create'),
    path('cases/<int:case_id>/edit/', views.case_edit, name='case_edit'),
    path('cases/<int:case_id>/delete/', views.case_delete, name='case_delete'),

    # 导出
    path('requirements/<int:req_id>/export/excel/', views.export_excel_view, name='export_excel'),
    path('requirements/<int:req_id>/export/markdown/', views.export_markdown_view, name='export_markdown'),
]
