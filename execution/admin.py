from django.contrib import admin
from .models import CaseContract


@admin.register(CaseContract)
class CaseContractAdmin(admin.ModelAdmin):
    list_display = ('contract_id', 'title', 'project', 'status', 'source', 'priority', 'updated_at')
    list_filter = ('status', 'source', 'priority')
    search_fields = ('contract_id', 'title')
