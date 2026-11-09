import json
import re

from django.http import JsonResponse, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST

from test_manager.forms import MockDataForm
from test_manager.model.mockdata import MockData
from test_manager.utils.gen_data import auto_gen_data, generate_sql
from test_manager.views.common import paginate_queryset


@login_required
def mock_data_generator(request):
    if request.method == 'POST':
        form = MockDataForm(request.POST)
        if form.is_valid():
            try:
                fields = json.loads(request.POST.get('data') or '[]')
                num = int(request.POST.get('num') or 1)
                if not isinstance(fields, list) or num < 1:
                    raise ValueError('字段列表或生成数量不合法')
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                messages.error(request, f'生成参数错误: {exc}')
            else:
                mock_data = form.save(commit=False)
                mock_data.data = auto_gen_data(fields=fields, num=num)
                mock_data.created_by = request.user
                mock_data.save()
                messages.success(request, '数据生成成功')
                return redirect('mock-data-list')
    else:
        form = MockDataForm()
    return render(request, 'test_manager/mock_data_form.html', {'form': form, 'title': '生成数据'})


@login_required
@require_POST
def mock_data_preview(request):
    """前端实时预览接口，返回少量样本数据"""
    try:
        data = json.loads(request.body)
        fields = data.get('fields', [])
        num = min(int(data.get('num', 5)), 10)  # 预览最多 10 条
        result = auto_gen_data(fields=fields, num=num)
        return JsonResponse({'success': True, 'data': json.loads(result)})
    except (json.JSONDecodeError, ValueError, TypeError) as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=400)


@login_required
@require_POST
def mock_data_sql_preview(request):
    """前端 SQL 预览接口"""
    try:
        data = json.loads(request.body)
        fields = data.get('fields', [])
        num = min(int(data.get('num', 5)), 10)  # 预览最多 10 条
        table_name = data.get('table_name') or 'test_data'
        table_name = re.sub(r'[^\w]', '', str(table_name)) or 'test_data'
        sql = generate_sql(fields=fields, num=num, table_name=table_name)
        return JsonResponse({'success': True, 'sql': sql})
    except (json.JSONDecodeError, ValueError, TypeError) as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=400)


@login_required
def mock_data_list(request):
    all_mock_data = MockData.objects.all().order_by('-created_at')
    # 获取每页显示的记录数
    per_page = request.GET.get('per_page', 10)
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 10
    mock_data_list = paginate_queryset(request, all_mock_data, per_page)

    # 预解析每条数据的 JSON，供前端 json_script 使用
    mock_data_json = {}
    for md in mock_data_list:
        try:
            mock_data_json[str(md.id)] = json.loads(md.data)
        except (ValueError, TypeError):
            mock_data_json[str(md.id)] = []

    context = {
        'mock_data_list': mock_data_list,
        'mock_data_json': mock_data_json,
        'per_page': per_page,
    }
    return render(request, 'test_manager/mock_data.html', context)


@login_required
def mock_data_delete(request, pk):
    mock_data = get_object_or_404(MockData, pk=pk)
    if request.method == 'POST':
        mock_data.delete()
        messages.success(request, '数据删除成功')
        return redirect('mock-data-list')
    return render(request, 'test_manager/mock_data_delete.html', {'mock_data': mock_data})


@login_required
def mock_data_export(request, pk):
    mock_data = get_object_or_404(MockData, pk=pk)
    try:
        data = json.loads(mock_data.data)
    except (ValueError, TypeError):
        return JsonResponse({'success': False, 'error': '数据格式错误'}, status=400)
    json_str = json.dumps(data, ensure_ascii=False, indent=2)
    # 创建响应对象
    response = HttpResponse(json_str, content_type='application/json')
    # 设置Content-Disposition为附件下载，并指定文件名
    response['Content-Disposition'] = 'attachment; filename="mock_data.json"'
    return response
