"""AI 生成用例的后台执行器（线程模式，与 test_manager/async_executor.py 一致）"""
import logging
import threading

from django.db import connection, transaction
from django.utils import timezone

from .llm_service import generate_test_cases_with_skill
from .models import GenerationTask, TestCase

logger = logging.getLogger(__name__)


class GenerationError(Exception):
    """生成任务失败（消息面向用户）"""


def start_generation_task(task_id):
    thread = threading.Thread(target=run_generation_task, args=(task_id,), daemon=True)
    thread.start()
    return thread


def run_generation_task(task_id, reset_connection=True):
    """执行生成任务；reset_connection=False 供测试在 TestCase 事务内同步调用"""
    if reset_connection:
        connection.close()

    try:
        task = GenerationTask.objects.select_related('requirement').get(id=task_id)
        req = task.requirement

        GenerationTask.objects.filter(id=task.id).update(
            status=GenerationTask.STATUS_RUNNING,
            stage=GenerationTask.STAGE_CALLING,
            started_at=timezone.now(),
        )

        llm_cases = generate_test_cases_with_skill(
            raw_text=req.raw_text.strip() if req.raw_text else '',
            attachment_text=req.attachment_text.strip() if req.attachment_text else '',
            skill_prompt=task.skill_prompt,
            model=task.model_value,
            stage_callback=lambda stage: GenerationTask.objects.filter(id=task_id).update(stage=stage),
        )

        if not llm_cases:
            raise GenerationError(
                f'技能「{task.skill_name}」未生成可用用例：模型未返回可解析的 JSON，'
                '请检查 API Key、换模型或调整技能提示词。'
            )

        GenerationTask.objects.filter(id=task.id).update(stage=GenerationTask.STAGE_SAVING)

        saved_count = 0
        with transaction.atomic():
            if task.clear_existing:
                req.testcase_set.filter(is_auto_generated=True).delete()
            existing_titles = set(req.testcase_set.values_list('title', flat=True))
            for case_data in llm_cases:
                title = case_data.get('title', '').strip()
                if not title or title in existing_titles:
                    continue
                existing_titles.add(title)
                try:
                    TestCase.objects.create(
                        requirement=req,
                        title=title,
                        preconditions=case_data.get('preconditions', ''),
                        steps=case_data.get('steps', []),
                        expected_result=case_data.get('expected_result', ''),
                        priority=case_data.get('priority', 'Medium'),
                        category=case_data.get('category', '功能测试'),
                        is_auto_generated=True,
                    )
                    saved_count += 1
                except Exception as exc:  # aqg: top-level boundary
                    logger.error('保存测试用例失败: %s | %s', title, exc)

        GenerationTask.objects.filter(id=task.id).update(
            status=GenerationTask.STATUS_SUCCESS,
            stage=GenerationTask.STAGE_DONE,
            cases_created=saved_count,
            finished_at=timezone.now(),
        )
        logger.info('AI 生成用例完成：需求 %s，新增 %s 条', req.id, saved_count)
    except Exception as exc:  # aqg: top-level boundary
        logger.exception('AI 生成用例失败：task %s', task_id)
        GenerationTask.objects.filter(id=task_id).update(
            status=GenerationTask.STATUS_FAILED,
            stage=GenerationTask.STAGE_FAILED,
            error_message=str(exc)[:2000],
            finished_at=timezone.now(),
        )
    finally:
        if reset_connection:
            connection.close()
