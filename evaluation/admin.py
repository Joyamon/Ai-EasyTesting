from django.contrib import admin

from .models import EvalCase, EvalDataset, EvalRun, TraceSample


@admin.register(EvalDataset)
class EvalDatasetAdmin(admin.ModelAdmin):
    list_display = ('name', 'project', 'kind', 'updated_at')
    list_filter = ('kind', 'project')


@admin.register(EvalCase)
class EvalCaseAdmin(admin.ModelAdmin):
    list_display = ('dataset', 'case_type', 'category', 'tag', 'created_at')
    list_filter = ('case_type', 'category', 'dataset')


@admin.register(TraceSample)
class TraceSampleAdmin(admin.ModelAdmin):
    list_display = ('trace_id', 'project', 'security_flags', 'updated_at')
    list_filter = ('project',)


@admin.register(EvalRun)
class EvalRunAdmin(admin.ModelAdmin):
    list_display = ('id', 'project', 'dataset', 'kind', 'verdict', 'gate_verdict',
                    'llm_calls', 'created_at')
    list_filter = ('kind', 'verdict', 'project')
    readonly_fields = ('metrics', 'results', 'checks', 'reasons', 'junit')
