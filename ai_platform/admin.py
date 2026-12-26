from django.contrib import admin

from .models import (
    AgentRun, CaseContract, EvidenceBundle, FailureCluster,
    GateEvaluation, HealingSuggestion, QualityGate,
)


@admin.register(AgentRun)
class AgentRunAdmin(admin.ModelAdmin):
    list_display = ('id', 'agent_type', 'project', 'status', 'verdict', 'model_value', 'created_at')
    list_filter = ('agent_type', 'status', 'verdict')
    search_fields = ('input_summary', 'error_message')


@admin.register(CaseContract)
class CaseContractAdmin(admin.ModelAdmin):
    list_display = ('contract_id', 'title', 'project', 'status', 'source', 'priority', 'version', 'updated_at')
    list_filter = ('status', 'source', 'priority')
    search_fields = ('contract_id', 'title')


@admin.register(EvidenceBundle)
class EvidenceBundleAdmin(admin.ModelAdmin):
    list_display = ('id', 'verdict', 'completeness', 'contract', 'test_run', 'created_at')
    list_filter = ('verdict',)


@admin.register(QualityGate)
class QualityGateAdmin(admin.ModelAdmin):
    list_display = ('name', 'project', 'gate_type', 'is_active', 'updated_at')
    list_filter = ('gate_type', 'is_active')


@admin.register(GateEvaluation)
class GateEvaluationAdmin(admin.ModelAdmin):
    list_display = ('id', 'gate', 'verdict', 'passed', 'evaluated_at')
    list_filter = ('verdict', 'passed')


@admin.register(FailureCluster)
class FailureClusterAdmin(admin.ModelAdmin):
    list_display = ('fingerprint', 'project', 'category', 'occurrences', 'status', 'last_seen')
    list_filter = ('category', 'status')
    search_fields = ('fingerprint', 'summary')


@admin.register(HealingSuggestion)
class HealingSuggestionAdmin(admin.ModelAdmin):
    list_display = ('id', 'contract', 'strategy', 'verified', 'status', 'created_at')
    list_filter = ('strategy', 'verified', 'status')
