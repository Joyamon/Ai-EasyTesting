from django.contrib import admin
from .models import GateEvaluation, QualityGate


@admin.register(QualityGate)
class QualityGateAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'project', 'gate_type', 'is_active', 'updated_at')
    list_filter = ('gate_type', 'is_active')


@admin.register(GateEvaluation)
class GateEvaluationAdmin(admin.ModelAdmin):
    list_display = ('id', 'gate', 'verdict', 'passed', 'evaluated_at')
    list_filter = ('verdict', 'passed')
