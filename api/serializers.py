from rest_framework import serializers

from agents.models import AgentRun
from defects.models import Defect, ExplorationRun
from evidence.models import EvidenceBundle
from evaluation.models import EvalCase, EvalDataset, EvalRun, TraceSample
from execution.models import CaseContract
from gates.models import GateEvaluation, QualityGate
from knowledge.models import KnowledgeDocument
from orchestration.models import Project, Requirement, TaskRun, TestPlan


class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = '__all__'
        read_only_fields = ('created_by', 'created_at', 'updated_at')


class RequirementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Requirement
        fields = '__all__'
        read_only_fields = ('created_at', 'updated_at')


class TestPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = TestPlan
        fields = '__all__'
        read_only_fields = ('created_at',)


class TaskRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskRun
        fields = '__all__'
        read_only_fields = ('status', 'verdict', 'output_json', 'celery_task_id',
                            'error_message', 'started_at', 'finished_at', 'created_at')


class KnowledgeDocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = KnowledgeDocument
        fields = '__all__'
        read_only_fields = ('content', 'created_at')


class CaseContractSerializer(serializers.ModelSerializer):
    class Meta:
        model = CaseContract
        fields = '__all__'
        read_only_fields = ('created_by', 'created_at', 'updated_at')


class EvidenceBundleSerializer(serializers.ModelSerializer):
    contract_id = serializers.SerializerMethodField()
    contract_title = serializers.SerializerMethodField()

    class Meta:
        model = EvidenceBundle
        fields = '__all__'

    def get_contract_id(self, obj):
        return obj.contract.contract_id if obj.contract else ''

    def get_contract_title(self, obj):
        return obj.contract.title if obj.contract else ''


class AgentRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = AgentRun
        fields = '__all__'


class QualityGateSerializer(serializers.ModelSerializer):
    class Meta:
        model = QualityGate
        fields = '__all__'


class GateEvaluationSerializer(serializers.ModelSerializer):
    class Meta:
        model = GateEvaluation
        fields = '__all__'


class DefectSerializer(serializers.ModelSerializer):
    contract_id = serializers.SerializerMethodField()

    class Meta:
        model = Defect
        fields = ('id', 'project', 'contract', 'contract_id', 'evidence', 'title',
                  'category', 'severity', 'status', 'fingerprint', 'reason',
                  'reproduction', 'occurrences', 'auto_created', 'created_at', 'updated_at')

    def get_contract_id(self, obj):
        return obj.contract.contract_id if obj.contract else ''


class ExplorationRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExplorationRun
        fields = ('id', 'project', 'task_run', 'role', 'goal', 'actions', 'contract',
                  'verdict', 'contracts', 'replays', 'defects', 'skipped_flaky',
                  'environment_issues', 'reasons', 'created_at')


class EvalDatasetSerializer(serializers.ModelSerializer):
    class Meta:
        model = EvalDataset
        fields = ('id', 'project', 'name', 'description', 'kind', 'tags',
                  'created_at', 'updated_at')


class EvalCaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = EvalCase
        fields = ('id', 'dataset', 'case_type', 'category', 'input_text', 'expected_output',
                  'rubric', 'context', 'forbidden_patterns', 'trace_id', 'tag', 'created_at')


class TraceSampleSerializer(serializers.ModelSerializer):
    class Meta:
        model = TraceSample
        fields = ('id', 'project', 'trace_id', 'input_text', 'actual_output',
                  'context', 'tags', 'security_flags', 'created_at', 'updated_at')


class EvalRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = EvalRun
        fields = ('id', 'project', 'dataset', 'task_run', 'kind', 'target', 'use_judge',
                  'model_value', 'status', 'verdict', 'gate_verdict', 'llm_calls',
                  'metrics', 'results', 'checks', 'reasons', 'junit',
                  'created_at', 'finished_at')
