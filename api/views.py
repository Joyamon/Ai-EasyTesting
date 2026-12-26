"""统一 REST API：接入层（业务编排 / 知识 / Agent / 契约 / 证据 / 门禁 / MCP）。"""
import re

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import (
    AgentRunSerializer, CaseContractSerializer, DefectSerializer, EvalCaseSerializer,
    EvalDatasetSerializer, EvalRunSerializer, EvidenceBundleSerializer,
    ExplorationRunSerializer, GateEvaluationSerializer, KnowledgeDocumentSerializer,
    ProjectSerializer, QualityGateSerializer, RequirementSerializer, TaskRunSerializer,
    TestPlanSerializer, TraceSampleSerializer,
)
from agents.models import AgentRun
from agents.registry import get_agent
from defects.models import Defect, ExplorationRun
from defects.service import auto_triage_defect, run_exploration, verify_change
from evaluation.models import EvalCase, EvalDataset, EvalRun, TraceSample
from evaluation.service import ingest_trace, mask_sensitive, run_evaluation
from evidence.models import EvidenceBundle
from execution.contracts import export_contract, import_contract
from execution.models import CaseContract
from gates.models import GateEvaluation, QualityGate
from gates.rules import (
    evaluate_gate, failure_clusters_from_evidence, flaky_from_evidence, metrics_from_evidence,
)
from knowledge.models import KnowledgeDocument
from knowledge.services import KnowledgeService
from mcp_server.protocol import handle_request
from orchestration.models import Project, Requirement, TaskRun, TestPlan
from orchestration.tasks import dispatch_gate, dispatch_generation, dispatch_replay


def _project_filter(queryset, request, field='project_id', required=False):
    pid = str(request.query_params.get(field) or '').strip()
    if not pid:
        return queryset.none() if required else queryset
    if not re.fullmatch(r'[0-9]{1,18}', pid):
        raise ValidationError({field: 'project_id 必须是 1~18 位数字'})
    return queryset.filter(**{field: int(pid)})


def _get_project(value):
    """严格校验 ASCII 数字项目主键，避免 ORM ValueError 与跨项目读取。"""
    pid = str(value or '').strip()
    if not re.fullmatch(r'[0-9]{1,18}', pid):
        return None
    return Project.objects.filter(id=int(pid)).first()


class ProjectViewSet(viewsets.ModelViewSet):
    queryset = Project.objects.all()
    serializer_class = ProjectSerializer

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user if self.request.user.is_authenticated else None)


class RequirementViewSet(viewsets.ModelViewSet):
    queryset = Requirement.objects.all()
    serializer_class = RequirementSerializer

    def get_queryset(self):
        return _project_filter(super().get_queryset(), self.request)


class TestPlanViewSet(viewsets.ModelViewSet):
    queryset = TestPlan.objects.all()
    serializer_class = TestPlanSerializer

    def get_queryset(self):
        return _project_filter(super().get_queryset(), self.request)


class TaskRunViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = TaskRun.objects.all()
    serializer_class = TaskRunSerializer

    def get_queryset(self):
        return _project_filter(super().get_queryset(), self.request)


class KnowledgeDocumentViewSet(viewsets.ModelViewSet):
    queryset = KnowledgeDocument.objects.all()
    serializer_class = KnowledgeDocumentSerializer

    def get_queryset(self):
        return _project_filter(super().get_queryset(), self.request)

    @action(detail=False, methods=['post'])
    def ingest(self, request):
        """录入文本知识并自动分块向量化。"""
        project_id = request.data.get('project_id')
        project = Project.objects.filter(id=project_id).first()
        if not project:
            return Response({'error': '项目不存在'}, status=status.HTTP_404_NOT_FOUND)
        content = request.data.get('content') or ''
        if not content.strip():
            return Response({'error': '内容为空'}, status=status.HTTP_400_BAD_REQUEST)
        doc = KnowledgeService.ingest(
            project, request.data.get('title') or '未命名知识文档', content,
            source_type=request.data.get('source_type', 'manual'),
        )
        return Response({**self.get_serializer(doc).data, 'chunks': doc.chunks.count()},
                        status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'])
    def search(self, request):
        project = Project.objects.filter(id=request.query_params.get('project_id')).first()
        if not project:
            return Response({'error': '项目不存在'}, status=status.HTTP_404_NOT_FOUND)
        hits = KnowledgeService.retrieve(project, request.query_params.get('q', ''),
                                         top_k=request.query_params.get('top_k'))
        return Response({'hits': hits})


class CaseContractViewSet(viewsets.ModelViewSet):
    queryset = CaseContract.objects.all()
    serializer_class = CaseContractSerializer

    def get_queryset(self):
        return _project_filter(super().get_queryset(), self.request)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user if self.request.user.is_authenticated else None)

    @action(detail=False, methods=['post'])
    def import_yaml(self, request):
        project = Project.objects.filter(id=request.data.get('project_id')).first()
        if not project:
            return Response({'error': '项目不存在'}, status=status.HTTP_404_NOT_FOUND)
        data, errors = import_contract(request.data.get('yaml_text') or '')
        if data is None:
            return Response({'error': '契约校验失败', 'details': errors},
                            status=status.HTTP_400_BAD_REQUEST)
        from orchestration.models import Requirement

        traceability = data.get('traceability') or {}
        req_id = traceability.get('requirement_id')
        requirement = None
        if req_id not in (None, ''):
            try:
                rid = int(req_id)
            except (TypeError, ValueError):
                return Response({'error': 'traceability.requirement_id 必须为数字'},
                                status=status.HTTP_400_BAD_REQUEST)
            requirement = Requirement.objects.filter(id=rid, project=project).first()
            if requirement is None:
                return Response({'error': 'traceability.requirement_id 在当前项目不存在'},
                                status=status.HTTP_400_BAD_REQUEST)
        defaults = {
            'title': data['title'], 'yaml_content': export_contract(data),
            'status': data.get('status', 'draft'), 'source': data.get('source', 'manual'),
            'priority': data.get('priority', 'P2'),
            'traceability': traceability,
            'tags': data.get('tags') or [],
        }
        if requirement is not None:
            defaults['requirement'] = requirement
        obj, _ = CaseContract.objects.update_or_create(
            project=project, contract_id=data['id'], defaults=defaults,
        )
        return Response(self.get_serializer(obj).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'])
    def export_yaml(self, request, pk=None):
        return Response({'yaml': self.get_object().yaml_content})

    @action(detail=True, methods=['post'])
    def replay(self, request, pk=None):
        contract = self.get_object()
        run = TaskRun.objects.create(
            project=contract.project, task_type='replay',
            input_json={'contract_id': contract.id, 'base_url': request.data.get('base_url', '')},
            triggered_by=request.user if request.user.is_authenticated else None,
        )
        outcome = dispatch_replay.delay(run.id, contract.id, request.data.get('base_url', ''))
        return Response({'task_run_id': run.id, **(outcome.get() if hasattr(outcome, 'get') else outcome)})


class EvidenceBundleViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = EvidenceBundle.objects.all()
    serializer_class = EvidenceBundleSerializer

    def get_queryset(self):
        qs = _project_filter(super().get_queryset(), self.request).select_related('contract')
        verdict = self.request.query_params.get('verdict')
        return qs.filter(verdict=verdict) if verdict else qs


class AgentRunViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AgentRun.objects.all()
    serializer_class = AgentRunSerializer

    def get_queryset(self):
        return _project_filter(super().get_queryset(), self.request, required=True)


class AgentDispatchView(APIView):
    """触发单个 Agent，记录 AgentRun。"""

    def post(self, request):
        agent_type = request.data.get('agent_type')
        try:
            agent = get_agent(agent_type)
        except KeyError:
            return Response({'error': f'未知 Agent: {agent_type}'}, status=status.HTTP_400_BAD_REQUEST)
        context = dict(request.data.get('context') or {})
        pid = str(request.data.get('project_id') or '').strip()
        if pid:
            project = _get_project(pid)
            if project is None:
                return Response({'error': '项目不存在'}, status=status.HTTP_404_NOT_FOUND)
            context['project_id'] = project.id
            context['project'] = project
        result = agent.execute(
            context, user=request.user,
            model_value=request.data.get('model_value', ''),
        )
        return Response(result)


class QualityGateViewSet(viewsets.ModelViewSet):
    queryset = QualityGate.objects.all()
    serializer_class = QualityGateSerializer

    def get_queryset(self):
        return _project_filter(super().get_queryset(), self.request)

    @action(detail=True, methods=['post'])
    def evaluate(self, request, pk=None):
        gate = self.get_object()
        results = request.data.get('results')
        if results is not None and not isinstance(results, list):
            return Response({'error': 'results 必须为数组或省略'}, status=status.HTTP_400_BAD_REQUEST)
        outcome = evaluate_gate(
            gate.project, gate_id=gate.id, metrics=request.data.get('metrics'),
            results=results,
        )
        return Response(outcome)


class GateEvaluationViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GateEvaluation.objects.all()
    serializer_class = GateEvaluationSerializer


class PipelineView(APIView):
    """P0 端到端闭环：需求 -> 知识检索 -> 契约生成 -> 回放 -> 门禁评估。"""

    def post(self, request):
        project = Project.objects.filter(id=request.data.get('project_id')).first()
        if project is None:
            return Response({'error': '项目不存在'}, status=status.HTTP_404_NOT_FOUND)
        requirement = Requirement.objects.filter(id=request.data.get('requirement_id'),
                                                 project=project).first()
        if requirement is None:
            return Response({'error': '需求不存在'}, status=status.HTTP_404_NOT_FOUND)

        mode = request.data.get('mode', 'rule_based')
        generation_run = TaskRun.objects.create(
            project=project, task_type='generate',
            input_json={'requirement_id': requirement.id},
            triggered_by=request.user if request.user.is_authenticated else None,
        )
        gen_outcome = dispatch_generation.delay(
            generation_run.id, mode=mode, model_value=request.data.get('model_value', '')
        )
        gen_result = gen_outcome.get() if hasattr(gen_outcome, 'get') else gen_outcome

        replay_results = []
        for contract in CaseContract.objects.filter(
            project=project, requirement=requirement, status__in=('draft', 'reviewed', 'active')
        ):
            replay_run = TaskRun.objects.create(
                project=project, task_type='replay',
                input_json={'contract_id': contract.id},
                triggered_by=request.user if request.user.is_authenticated else None,
            )
            outcome = dispatch_replay.delay(replay_run.id, contract.id,
                                            request.data.get('base_url', ''))
            data = outcome.get() if hasattr(outcome, 'get') else outcome
            replay_results.append({'id': contract.contract_id, 'title': contract.title,
                                   'verdict': data.get('verdict'), 'reasons': data.get('reasons', [])})

        gate_run = TaskRun.objects.create(
            project=project, task_type='gate', triggered_by=request.user if request.user.is_authenticated else None,
        )
        gate_outcome = dispatch_gate.delay(gate_run.id, request.data.get('gate_id'),
                                           request.data.get('metrics'))
        gate_result = gate_outcome.get() if hasattr(gate_outcome, 'get') else gate_outcome
        return Response({
            'generation': gen_result,
            'replays': replay_results,
            'gate': gate_result,
            'task_runs': [generation_run.id, gate_run.id],
        })


class DefectViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Defect.objects.select_related('contract', 'evidence')
    serializer_class = DefectSerializer

    def get_queryset(self):
        qs = _project_filter(super().get_queryset(), self.request, required=True)
        status_value = self.request.query_params.get('status')
        category = self.request.query_params.get('category')
        if status_value:
            qs = qs.filter(status=status_value)
        if category:
            qs = qs.filter(category=category)
        return qs

    @action(detail=False, methods=['post'])
    def report(self, request):
        """人工/编码 Agent 上报缺陷并按稳定指纹去重；标注 auto_created=False。"""
        project = _get_project(request.data.get('project_id'))
        if project is None:
            return Response({'error': '项目不存在'}, status=status.HTTP_404_NOT_FOUND)
        reason = str(request.data.get('reason') or '').strip()[:500]
        if not reason:
            return Response({'error': 'reason 不能为空'}, status=status.HTTP_400_BAD_REQUEST)
        cid = str(request.data.get('contract_id') or '').strip()
        contract = (CaseContract.objects.filter(project=project, contract_id=cid).first()
                    if cid else None)
        try:
            defect, created = auto_triage_defect(
                project, contract, reason, severity=request.data.get('severity', 'P2'),
                auto_created=False,
            )
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(DefectSerializer(defect).data,
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class ExplorationRunViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ExplorationRun.objects.select_related('project', 'contract')
    serializer_class = ExplorationRunSerializer

    def get_queryset(self):
        return _project_filter(super().get_queryset(), self.request, required=True)


class ExplorationRunView(APIView):
    """触发探索式测试巡检：编译草案 → 确定性回放 → 二次复现 → 自动提单。"""

    def post(self, request):
        project = _get_project(request.data.get('project_id'))
        if project is None:
            return Response({'error': '项目不存在'}, status=status.HTTP_404_NOT_FOUND)
        run = TaskRun.objects.create(
            project=project, task_type='explore',
            input_json={k: v for k, v in request.data.items() if k != 'project_id'},
            triggered_by=request.user if request.user.is_authenticated else None,
        )
        try:
            outcome = run_exploration(
                project, goal=request.data.get('goal', ''), role=request.data.get('role', 'qa'),
                actions=request.data.get('actions'), contract_ids=request.data.get('contract_ids'),
                base_url=request.data.get('base_url', ''), task_run=run,
            )
        except (ValueError, TypeError) as exc:
            outcome = {'verdict': 'unknown', 'reasons': [str(exc)],
                       'compiled_contracts': [], 'contracts': [], 'replays': [],
                       'defects': [], 'skipped_flaky': [], 'environment_issues': [], 'llm_calls': 0}
            run.mark_finished(verdict='unknown', output=outcome, error=str(exc))
            return Response(outcome, status=status.HTTP_400_BAD_REQUEST)
        finally:
            if run.status in ('pending', 'running'):
                run.mark_finished(verdict=outcome['verdict'], output=outcome)
        return Response({**outcome, 'task_run_id': run.id})


class ChangeVerifyView(APIView):
    """编码 Agent 自助验证变更：零 LLM 回放 + 门禁 + JUnit。"""

    def post(self, request):
        project = _get_project(request.data.get('project_id'))
        if project is None:
            return Response({'error': '项目不存在'}, status=status.HTTP_404_NOT_FOUND)
        run = TaskRun.objects.create(
            project=project, task_type='verify',
            input_json={k: v for k, v in request.data.items() if k != 'project_id'},
            triggered_by=request.user if request.user.is_authenticated else None,
        )
        try:
            outcome = verify_change(
                project, contract_ids=request.data.get('contract_ids'),
                gate_id=request.data.get('gate_id'), base_url=request.data.get('base_url', ''),
                task_run=run,
            )
        except (ValueError, TypeError) as exc:
            outcome = {'verdict': 'unknown', 'reasons': [str(exc)], 'llm_calls': 0,
                       'replays': [], 'metrics': {}, 'checks': [], 'gate_verdict': 'unknown'}
            run.mark_finished(verdict='unknown', output=outcome, error=str(exc))
            return Response(outcome, status=status.HTTP_400_BAD_REQUEST)
        finally:
            if run.status in ('pending', 'running'):
                run.mark_finished(verdict=outcome['verdict'], output=outcome)
        return Response({**outcome, 'task_run_id': run.id})


class EvalDatasetViewSet(viewsets.ModelViewSet):
    queryset = EvalDataset.objects.all()
    serializer_class = EvalDatasetSerializer

    def get_queryset(self):
        return _project_filter(super().get_queryset(), self.request, required=True)


class EvalCaseViewSet(viewsets.ModelViewSet):
    queryset = EvalCase.objects.select_related('dataset')
    serializer_class = EvalCaseSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        pid = str(self.request.query_params.get('project_id') or '').strip()
        dsid = str(self.request.query_params.get('dataset_id') or '').strip()
        if pid:
            if not re.fullmatch(r'[0-9]{1,18}', pid):
                raise ValidationError({'project_id': 'project_id 必须是 1~18 位数字'})
            qs = qs.filter(dataset__project_id=int(pid))
        elif dsid:
            if not re.fullmatch(r'[0-9]{1,18}', dsid):
                raise ValidationError({'dataset_id': 'dataset_id 必须是 1~18 位数字'})
            qs = qs.filter(dataset_id=int(dsid))
        else:
            return qs.none()
        return qs

    def perform_create(self, serializer):
        dataset = serializer.validated_data.get('dataset')
        pid = str(self.request.query_params.get('project_id') or '').strip()
        if pid and dataset and str(dataset.project_id) != pid:
            raise ValidationError({'dataset': '评测集不属于当前项目'})
        serializer.save()

    def perform_update(self, serializer):
        dataset = serializer.validated_data.get('dataset') or serializer.instance.dataset
        pid = str(self.request.query_params.get('project_id') or '').strip()
        if pid and dataset and str(dataset.project_id) != pid:
            raise ValidationError({'dataset': '评测集不属于当前项目'})
        serializer.save()


class TraceSampleViewSet(viewsets.ModelViewSet):
    queryset = TraceSample.objects.all()
    serializer_class = TraceSampleSerializer

    def get_queryset(self):
        return _project_filter(super().get_queryset(), self.request, required=True)

    def perform_create(self, serializer):
        data = serializer.validated_data
        serializer.instance = ingest_trace(
            data['project'], data['trace_id'], data.get('input_text', ''),
            data.get('actual_output', ''),
            context=data.get('context'), tags=data.get('tags'))

    def perform_update(self, serializer):
        from evaluation.service import security_scan

        data = serializer.validated_data
        raw = str(data.get('actual_output') or '')
        flags, indeterminate = security_scan(raw)
        data['actual_output'] = mask_sensitive(raw)
        data['security_flags'] = list(dict.fromkeys([
            *(self.get_object().security_flags or []),
            *flags, *(['scan_indeterminate'] if indeterminate else []),
        ]))
        serializer.save()


class EvalRunViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = EvalRun.objects.select_related('dataset', 'task_run')
    serializer_class = EvalRunSerializer

    def get_queryset(self):
        return _project_filter(super().get_queryset(), self.request, required=True)


class EvalRunView(APIView):
    """执行评测集：默认零 LLM，按 rubric / 安全规则 / 可选 Judge 输出三态判定与 JUnit。"""

    def post(self, request):
        project = _get_project(request.data.get('project_id'))
        if project is None:
            return Response({'error': '项目不存在'}, status=status.HTTP_404_NOT_FOUND)
        dsid = str(request.data.get('dataset_id') or '').strip()
        dataset = (EvalDataset.objects.filter(id=int(dsid), project=project).first()
                   if re.fullmatch(r'[0-9]{1,18}', dsid) else None)
        if dataset is None:
            return Response({'error': '评测集不存在'}, status=status.HTTP_404_NOT_FOUND)
        run = TaskRun.objects.create(
            project=project, task_type='evaluate',
            input_json={k: v for k, v in request.data.items() if k != 'project_id'},
            triggered_by=request.user if request.user.is_authenticated else None,
        )
        try:
            outcome = run_evaluation(
                project, dataset,
                use_judge=bool(request.data.get('use_judge', False)),
                target=str(request.data.get('target', 'auto'))[:20],
                model_value=str(request.data.get('model_value', ''))[:120],
                task_run=run,
            )
        except ValueError as exc:
            outcome = {'verdict': 'unknown', 'reasons': [str(exc)],
                       'llm_calls': 0, 'metrics': {}, 'results': [], 'checks': [],
                       'gate_verdict': 'unknown', 'junit': ''}
            run.mark_finished(verdict='unknown', output=outcome, error=str(exc))
            return Response(outcome, status=status.HTTP_400_BAD_REQUEST)
        finally:
            if run.status in ('pending', 'running'):
                run.mark_finished(verdict=outcome['verdict'], output=outcome)
        return Response({**outcome, 'task_run_id': run.id})


class TraceIngestView(APIView):
    """录入线上 trace：先安全扫描再脱敏落库，供回归评测使用。"""

    def post(self, request):
        project = _get_project(request.data.get('project_id'))
        if project is None:
            return Response({'error': '项目不存在'}, status=status.HTTP_404_NOT_FOUND)
        try:
            sample = ingest_trace(
                project, request.data.get('trace_id', ''),
                request.data.get('input_text', ''), request.data.get('actual_output', ''),
                context=request.data.get('context'), tags=request.data.get('tags'),
            )
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(TraceSampleSerializer(sample).data, status=status.HTTP_201_CREATED)


class AnalysisView(APIView):
    """P2 失败归因聚类与 flaky 检测。"""

    def get(self, request):
        return self._analyze(request.query_params.get('project_id'))

    def post(self, request):
        return self._analyze(request.data.get('project_id') if isinstance(request.data, dict) else None)

    @staticmethod
    def _analyze(project_id):
        pid = str(project_id or '').strip()
        if not re.fullmatch(r'[0-9]{1,18}', pid):
            return Response({'error': 'project_id 必须是 1~18 位数字'}, status=status.HTTP_400_BAD_REQUEST)
        project = Project.objects.filter(id=int(pid)).first()
        if project is None:
            return Response({'error': '项目不存在'}, status=status.HTTP_404_NOT_FOUND)
        flaky = flaky_from_evidence(project)
        return Response({
            'project_id': project.id,
            'flaky': flaky,
            'clusters': failure_clusters_from_evidence(project),
            'metrics': metrics_from_evidence(project, flaky=flaky),
        })


class MCPEndpoint(APIView):
    def post(self, request):
        return Response(handle_request(request.data))
