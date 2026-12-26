"""AI 测试平台 REST API（DRF），与现有 /api/ 风格保持一致。"""
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from .agents import AnalyzerAgent, GeneratorAgent, HealerAgent, OptimizerAgent, PlannerAgent
from .contracts import SCHEMA_VERSION, export_contract, import_contract, replay_contract
from .evidence import VERDICT_UNKNOWN
from .gates import DEFAULT_RULES, evaluate_rules, junit_xml
from .mcp_server import handle_request
from .models import (
    AgentRun, CaseContract, EvidenceBundle, FailureCluster,
    GateEvaluation, HealingSuggestion, QualityGate,
)


class AgentRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = AgentRun
        fields = '__all__'


class CaseContractSerializer(serializers.ModelSerializer):
    class Meta:
        model = CaseContract
        fields = '__all__'
        read_only_fields = ('created_by', 'created_at', 'updated_at')


class EvidenceBundleSerializer(serializers.ModelSerializer):
    class Meta:
        model = EvidenceBundle
        fields = '__all__'


class QualityGateSerializer(serializers.ModelSerializer):
    class Meta:
        model = QualityGate
        fields = '__all__'


class GateEvaluationSerializer(serializers.ModelSerializer):
    class Meta:
        model = GateEvaluation
        fields = '__all__'


class FailureClusterSerializer(serializers.ModelSerializer):
    class Meta:
        model = FailureCluster
        fields = '__all__'


class HealingSuggestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = HealingSuggestion
        fields = '__all__'
        read_only_fields = ('created_by', 'created_at')


class CaseContractViewSet(viewsets.ModelViewSet):
    queryset = CaseContract.objects.all()
    serializer_class = CaseContractSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        project_id = self.request.query_params.get('project_id')
        if project_id:
            qs = qs.filter(project_id=project_id)
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user if self.request.user.is_authenticated else None)

    @action(detail=False, methods=['post'])
    def import_yaml(self, request):
        yaml_text = request.data.get('yaml_text') or ''
        project_id = request.data.get('project_id')
        if not project_id:
            return Response({'error': '缺少 project_id'}, status=status.HTTP_400_BAD_REQUEST)
        data, errors = import_contract(yaml_text)
        if data is None:
            return Response({'error': '契约校验失败', 'details': errors},
                            status=status.HTTP_400_BAD_REQUEST)
        contract, _ = CaseContract.objects.update_or_create(
            project_id=project_id,
            contract_id=data['id'],
            defaults={
                'title': data['title'],
                'schema_version': data.get('schemaVersion', SCHEMA_VERSION),
                'yaml_content': export_contract(data),
                'status': data.get('status', 'draft'),
                'source': data.get('source', 'manual'),
                'priority': data.get('priority', 'P2'),
                'traceability': data.get('traceability') or {},
                'tags': data.get('tags') or [],
            },
        )
        return Response(self.get_serializer(contract).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'])
    def export_yaml(self, request, pk=None):
        return Response({'yaml': self.get_object().yaml_content})

    @action(detail=True, methods=['post'])
    def replay(self, request, pk=None):
        contract_obj = self.get_object()
        data, errors = import_contract(contract_obj.yaml_content)
        if data is None:
            return Response({'verdict': VERDICT_UNKNOWN, 'reasons': errors},
                            status=status.HTTP_400_BAD_REQUEST)
        outcome = replay_contract(
            data, base_url=request.data.get('base_url', ''),
            timeout=float(request.data.get('timeout') or 10.0),
        )
        bundle = EvidenceBundle.objects.create(
            contract=contract_obj,
            verdict=outcome['verdict'],
            completeness=outcome['completeness'],
            reasons=outcome['reasons'],
            steps=outcome['steps'],
            request_response={'variables': outcome.get('variables', {})},
        )
        return Response({'bundle_id': bundle.id, **outcome})

    @action(detail=False, methods=['post'])
    def from_requirement(self, request):
        """从 generator.Requirement 生成待审契约草案（引用现有 LLM 配置）。"""
        from generator.models import Requirement

        req_id = request.data.get('requirement_id')
        try:
            requirement = Requirement.objects.get(id=req_id)
        except (Requirement.DoesNotExist, TypeError, ValueError):
            return Response({'error': '需求不存在'}, status=status.HTTP_404_NOT_FOUND)

        text = '\n'.join(filter(None, [requirement.raw_text, requirement.attachment_text]))
        result = GeneratorAgent().execute(
            {'requirement_text': text, 'project_id': requirement.project_id,
             'trigger_source': 'requirement'},
            user=request.user,
            model_value=request.data.get('model_value', ''),
        )
        created = []
        for draft in result.get('contracts', []):
            obj, _ = CaseContract.objects.update_or_create(
                project_id=requirement.project_id,
                contract_id=draft['id'],
                defaults={
                    'requirement': requirement, 'title': draft['title'],
                    'yaml_content': export_contract(draft), 'status': 'draft',
                    'source': 'ai_generated', 'priority': draft.get('priority', 'P2'),
                    'traceability': {'requirement_id': requirement.id},
                    'created_by': request.user if request.user.is_authenticated else None,
                },
            )
            created.append(obj.contract_id)
        return Response({'verdict': result['verdict'], 'reasons': result.get('reasons', []),
                         'created_contracts': created, 'review_required': True})


class EvidenceBundleViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = EvidenceBundle.objects.all()
    serializer_class = EvidenceBundleSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        for param, field in (('contract_id', 'contract__contract_id'),
                             ('test_run_id', 'test_run_id'), ('verdict', 'verdict')):
            value = self.request.query_params.get(param)
            if value:
                qs = qs.filter(**{field: value})
        return qs


class AgentRunViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AgentRun.objects.all()
    serializer_class = AgentRunSerializer

    @action(detail=False, methods=['post'])
    def run(self, request):
        agent_type = request.data.get('agent_type')
        agents = {
            'generator': GeneratorAgent, 'planner': PlannerAgent, 'analyzer': AnalyzerAgent,
            'healer': HealerAgent, 'optimizer': OptimizerAgent,
        }
        agent_cls = agents.get(agent_type)
        if agent_cls is None:
            return Response({'error': f'未知 Agent: {agent_type}'}, status=status.HTTP_400_BAD_REQUEST)
        result = agent_cls().execute(request.data.get('context') or {}, user=request.user,
                                     model_value=request.data.get('model_value', ''))
        return Response(result)


def metrics_from_test_run(test_run) -> dict:
    """从 EasyTesting 的 TestRun/TestResult 汇总门禁指标。"""
    results = list(test_run.test_results.all())
    total = len(results)
    passed = sum(1 for r in results if r.status == 'passed')
    failed = sum(1 for r in results if r.status in ('failed', 'error'))
    unknown = sum(1 for r in results if r.status == 'skipped')
    p0_failed = sum(1 for r in results
                    if r.status in ('failed', 'error') and getattr(r.test_case, 'priority', '') == 'P0')
    bundles = list(EvidenceBundle.objects.filter(test_run=test_run))
    completeness = sum(b.completeness for b in bundles) / len(bundles) if bundles else 0.0
    return {
        'total': total, 'passed': passed, 'failed': failed, 'unknown': unknown,
        'p0_failed': p0_failed, 'evidence_completeness': completeness,
    }


class QualityGateViewSet(viewsets.ModelViewSet):
    queryset = QualityGate.objects.all()
    serializer_class = QualityGateSerializer

    @action(detail=True, methods=['post'])
    def evaluate(self, request, pk=None):
        from test_manager.model.models import TestRun

        gate = self.get_object()
        test_run_id = request.data.get('test_run')
        metrics = {}
        if test_run_id:
            try:
                metrics = metrics_from_test_run(TestRun.objects.get(id=test_run_id))
            except TestRun.DoesNotExist:
                return Response({'error': '测试运行记录不存在'}, status=status.HTTP_404_NOT_FOUND)
        metrics.update(request.data.get('metrics') or {})
        rules = request.data.get('rules') or gate.rules or DEFAULT_RULES
        outcome = evaluate_rules(rules, metrics)
        junit = junit_xml(gate.name, request.data.get('results') or [])
        evaluation = GateEvaluation.objects.create(
            gate=gate,
            test_run_id=test_run_id,
            verdict=outcome['verdict'],
            passed=outcome['passed'],
            metrics=outcome['metrics'],
            checks=outcome['checks'],
            junit_xml=junit,
        )
        return Response({'evaluation_id': evaluation.id, **outcome})


class FailureClusterViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = FailureCluster.objects.all()
    serializer_class = FailureClusterSerializer

    @action(detail=False, methods=['post'])
    def analyze(self, request):
        result = AnalyzerAgent().execute({'failures': request.data.get('failures') or [],
                                          'project_id': request.data.get('project_id'),
                                          'trigger_source': 'api'}, user=request.user)
        project_id = request.data.get('project_id')
        if project_id:
            for cluster_data in result.get('clusters', []):
                cluster, created = FailureCluster.objects.get_or_create(
                    project_id=project_id, fingerprint=cluster_data['fingerprint'],
                    defaults={
                        'category': cluster_data['category'],
                        'summary': cluster_data['sample_error'],
                        'root_cause': cluster_data,
                    },
                )
                if not created:
                    cluster.occurrences += cluster_data['count']
                    cluster.save(update_fields=['occurrences', 'last_seen'])
        return Response(result)


class HealingSuggestionViewSet(viewsets.ModelViewSet):
    queryset = HealingSuggestion.objects.all()
    serializer_class = HealingSuggestionSerializer

    @action(detail=False, methods=['post'])
    def suggest(self, request):
        """基于降级链生成候选修复；未校验通过时禁止自动应用。"""
        try:
            contract_obj = CaseContract.objects.get(id=request.data.get('contract_id'))
        except (CaseContract.DoesNotExist, TypeError, ValueError):
            return Response({'error': '用例契约不存在'}, status=status.HTTP_404_NOT_FOUND)
        result = HealerAgent().run({
            'original_locator': request.data.get('original_locator', ''),
            'suggested_locator': request.data.get('suggested_locator', ''),
            'strategy': request.data.get('strategy', 'text'),
            'verified': bool(request.data.get('verified', False)),
        })
        suggestion = result.get('suggestions', [{}])[0]
        obj = HealingSuggestion.objects.create(
            contract=contract_obj,
            original_locator=suggestion.get('original_locator', ''),
            suggested_locator=suggestion.get('suggested_locator', ''),
            strategy=suggestion.get('strategy', 'text'),
            verified=suggestion.get('verified', False),
            status='approved' if suggestion.get('verified') else 'proposed',
            created_by=request.user if request.user.is_authenticated else None,
        )
        return Response({'verdict': result['verdict'], 'reasons': result['reasons'],
                         'suggestion': self.get_serializer(obj).data})

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        obj = self.get_object()
        if not obj.verified:
            return Response({'error': '候选修复未经实时页面校验，禁止审批应用'},
                            status=status.HTTP_400_BAD_REQUEST)
        obj.status = 'applied'
        obj.save(update_fields=['status'])
        return Response(self.get_serializer(obj).data)


class MCPEndpoint(APIView):
    """MCP JSON-RPC over HTTP 端点。"""

    def post(self, request):
        return Response(handle_request(request.data))
