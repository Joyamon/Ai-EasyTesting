from django.contrib import admin
from .models import EvidenceBundle


@admin.register(EvidenceBundle)
class EvidenceBundleAdmin(admin.ModelAdmin):
    list_display = ('id', 'project', 'contract', 'verdict', 'completeness', 'created_at')
    list_filter = ('verdict', 'project')
