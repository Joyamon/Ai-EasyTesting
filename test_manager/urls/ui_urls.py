"""
UI 自动化测试 URL 配置
"""

from django.urls import path
from test_manager.views.ui_views import (
    ui_test_case_list,
    ui_test_case_create,
    ui_test_case_detail,
    ui_test_case_edit,
    ui_test_case_delete,
    ui_test_step_add,
    ui_test_step_edit,
    ui_test_step_delete,
    ui_test_run,
    ui_test_run_detail,
    ui_test_run_list, ui_test_run_delete, ui_test_case_reorder_steps, ui_test_run_status,
)
from test_manager.views.ui_suite_views import (
    ui_suite_list,
    ui_suite_create,
    ui_suite_detail,
    ui_suite_edit,
    ui_suite_delete,
    ui_suite_add_case,
    ui_suite_remove_case,
    ui_suite_reorder_cases,
    ui_suite_run,
    ui_suite_run_status,
)

urlpatterns = [
    # UI 测试用例
    path('ui-test-cases/', ui_test_case_list, name='ui_test_case_list'),
    path('ui-test-cases/create/', ui_test_case_create, name='ui_test_case_create'),
    path('ui-test-cases/<int:pk>/', ui_test_case_detail, name='ui_test_case_detail'),
    path('ui-test-cases/<int:pk>/edit/', ui_test_case_edit, name='ui_test_case_edit'),
    path('ui-test-cases/<int:pk>/delete/', ui_test_case_delete, name='ui_test_case_delete'),
    path('ui-test-cases/<int:pk>/run/', ui_test_run, name='ui_test_run'),
    path('ui-test-cases/<int:pk>/reorder-steps/', ui_test_case_reorder_steps, name='ui_test_case_reorder_steps'),
    # UI 测试步骤
    path('ui-test-cases/<int:test_case_id>/steps/add/', ui_test_step_add, name='ui_test_step_add'),
    path('ui-test-steps/<int:step_id>/edit/', ui_test_step_edit, name='ui_test_step_edit'),
    path('ui-test-steps/<int:step_id>/delete/', ui_test_step_delete, name='ui_test_step_delete'),

    # UI 测试运行
    path('ui-test-runs/', ui_test_run_list, name='ui_test_run_list'),
    path('ui-test-runs/<int:test_run_id>/status/', ui_test_run_status, name='ui_test_run_status'),
    path('ui-test-runs/<int:run_id>/', ui_test_run_detail, name='ui_test_run_detail'),
    path('ui-test-runs/<int:run_id>/delete/', ui_test_run_delete, name='ui_test_run_delete'),

    # ── UI 测试套件 ──────────────────────────────────────────────
    path('ui-test-suites/', ui_suite_list, name='ui_suite_list'),
    path('ui-test-suites/create/', ui_suite_create, name='ui_suite_create'),
    path('ui-test-suites/<int:pk>/', ui_suite_detail, name='ui_suite_detail'),
    path('ui-test-suites/<int:pk>/edit/', ui_suite_edit, name='ui_suite_edit'),
    path('ui-test-suites/<int:pk>/delete/', ui_suite_delete, name='ui_suite_delete'),
    path('ui-test-suites/<int:pk>/run/', ui_suite_run, name='ui_suite_run'),
    path('ui-test-suite-runs/<int:run_id>/status/', ui_suite_run_status, name='ui_suite_run_status'),
    # 套件内用例管理
    path('ui-test-suites/<int:pk>/cases/add/', ui_suite_add_case, name='ui_suite_add_case'),
    path('ui-test-suites/<int:pk>/cases/<int:suite_case_id>/remove/', ui_suite_remove_case, name='ui_suite_remove_case'),
    path('ui-test-suites/<int:pk>/cases/reorder/', ui_suite_reorder_cases, name='ui_suite_reorder_cases'),
]

