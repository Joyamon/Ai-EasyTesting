from django.contrib import admin

from .models import Defect, ExplorationRun


@admin.register(Defect)
class DefectAdmin(admin.ModelAdmin):
    list_display = ('id', 'category', 'severity', 'status', 'contract', 'occurrences', 'updated_at')
    list_filter = ('category', 'severity', 'status', 'auto_created')
    search_fields = ('title', 'reason', 'fingerprint')


@admin.register(ExplorationRun)
class ExplorationRunAdmin(admin.ModelAdmin):
    list_display = ('id', 'project', 'role', 'goal', 'verdict', 'created_at')
    list_filter = ('role', 'verdict')
