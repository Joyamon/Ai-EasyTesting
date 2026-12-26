from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AgentDispatchView, AgentRunViewSet, AnalysisView, CaseContractViewSet, EvidenceBundleViewSet,
    GateEvaluationViewSet, KnowledgeDocumentViewSet, MCPEndpoint, PipelineView,
    ProjectViewSet, QualityGateViewSet, RequirementViewSet, TaskRunViewSet, TestPlanViewSet,
)

router = DefaultRouter()
router.register(r'projects', ProjectViewSet, basename='project')
router.register(r'requirements', RequirementViewSet, basename='requirement')
router.register(r'plans', TestPlanViewSet, basename='plan')
router.register(r'task-runs', TaskRunViewSet, basename='task-run')
router.register(r'knowledge', KnowledgeDocumentViewSet, basename='knowledge')
router.register(r'contracts', CaseContractViewSet, basename='contract')
router.register(r'evidence', EvidenceBundleViewSet, basename='evidence')
router.register(r'agent-runs', AgentRunViewSet, basename='agent-run')
router.register(r'gates', QualityGateViewSet, basename='gate')
router.register(r'gate-evaluations', GateEvaluationViewSet, basename='gate-evaluation')

urlpatterns = [
    path('mcp/', MCPEndpoint.as_view(), name='mcp-http'),
    path('agents/run/', AgentDispatchView.as_view(), name='agent-dispatch'),
    path('pipeline/run/', PipelineView.as_view(), name='pipeline-run'),
    path('analysis/', AnalysisView.as_view(), name='analysis'),
    path('', include(router.urls)),
]
