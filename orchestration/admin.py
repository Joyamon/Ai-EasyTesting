from django.contrib import admin
from .models import Project, Requirement, TaskRun, TestPlan


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'created_by', 'created_at')


@admin.register(Requirement)
class RequirementAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'project', 'source', 'updated_at')
    list_filter = ('project', 'source')


@admin.register(TestPlan)
class TestPlanAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'project', 'status', 'created_at')
    list_filter = ('status',)


@admin.register(TaskRun)
class TaskRunAdmin(admin.ModelAdmin):
    list_display = ('id', 'task_type', 'project', 'status', 'verdict', 'created_at')
    list_filter = ('task_type', 'status', 'verdict')
