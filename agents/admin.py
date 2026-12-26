from django.contrib import admin
from .models import AgentRun


@admin.register(AgentRun)
class AgentRunAdmin(admin.ModelAdmin):
    list_display = ('id', 'agent_type', 'project', 'status', 'verdict', 'model_value', 'created_at')
    list_filter = ('agent_type', 'status', 'verdict')
