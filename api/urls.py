from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AgentDispatchView, AgentRunViewSet, AnalysisView, CaseContractViewSet, ChangeVerifyView,
    DefectViewSet, EvalCaseViewSet, EvalDatasetViewSet, EvalRunView, EvalRunViewSet,
    EvidenceBundleViewSet, ExplorationRunView, ExplorationRunViewSet,
    GateEvaluationViewSet, KnowledgeDocumentViewSet, MCPEndpoint, PipelineView,
    ProjectViewSet, QualityGateViewSet, RequirementViewSet, TaskRunViewSet, TestPlanViewSet,
    TraceIngestView, TraceSampleViewSet,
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
router.register(r'defects', DefectViewSet, basename='defect')
router.register(r'exploration-runs', ExplorationRunViewSet, basename='exploration-run')
router.register(r'evaluation/datasets', EvalDatasetViewSet, basename='eval-dataset')
router.register(r'evaluation/cases', EvalCaseViewSet, basename='eval-case')
router.register(r'evaluation/traces', TraceSampleViewSet, basename='eval-trace')
router.register(r'evaluation/runs', EvalRunViewSet, basename='eval-run')

urlpatterns = [
    path('mcp/', MCPEndpoint.as_view(), name='mcp-http'),
    path('agents/run/', AgentDispatchView.as_view(), name='agent-dispatch'),
    path('pipeline/run/', PipelineView.as_view(), name='pipeline-run'),
    path('analysis/', AnalysisView.as_view(), name='analysis'),
    path('exploration/run/', ExplorationRunView.as_view(), name='exploration-run'),
    path('changes/verify/', ChangeVerifyView.as_view(), name='change-verify'),
    path('evaluation/run/', EvalRunView.as_view(), name='eval-run-dispatch'),
    path('evaluation/traces/ingest/', TraceIngestView.as_view(), name='eval-trace-ingest'),
    path('', include(router.urls)),
]
