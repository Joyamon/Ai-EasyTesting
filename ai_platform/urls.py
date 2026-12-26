from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .api import (
    AgentRunViewSet, CaseContractViewSet, EvidenceBundleViewSet,
    FailureClusterViewSet, HealingSuggestionViewSet, MCPEndpoint,
    QualityGateViewSet,
)

router = DefaultRouter()
router.register(r'contracts', CaseContractViewSet, basename='ai-contract')
router.register(r'evidence', EvidenceBundleViewSet, basename='ai-evidence')
router.register(r'agents', AgentRunViewSet, basename='ai-agent')
router.register(r'gates', QualityGateViewSet, basename='ai-gate')
router.register(r'clusters', FailureClusterViewSet, basename='ai-cluster')
router.register(r'healing', HealingSuggestionViewSet, basename='ai-healing')

urlpatterns = [
    path('mcp/', MCPEndpoint.as_view(), name='ai-mcp-endpoint'),
    path('', include(router.urls)),
]
