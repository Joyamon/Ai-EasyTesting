from django.contrib.auth.models import User
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
import json
from test_manager.views.common import paginate_queryset


@login_required
def tester_list(request):
    """测试人员列表"""
    per_page = request.GET.get('per_page', 10)
    try:
        per_page = int(per_page)
    except ValueError:
        per_page = 10
    all_testers = User.objects.all()
    testers = paginate_queryset(request, all_testers, per_page)
    context = {
        'testers': testers,
        'per_page': per_page,
        'total_count': all_testers.count()
    }
    return render(request, 'test_manager/tester/tester_list.html', context=context)


@login_required
def delete_tester(request, pk):
    """删除测试人员（仅超级管理员）"""
    tester = get_object_or_404(User, pk=pk)

    if request.method == 'POST':
        if not request.user.is_superuser:
            messages.warning(request, '普通用户没有删除权限')
            return redirect('test_users_list')
        if tester == request.user:
            messages.warning(request, '不能删除自己')
            return redirect('test_users_list')
        if tester.is_superuser:
            messages.warning(request, '不能删除管理员')
            return redirect('test_users_list')
        name = tester.username
        tester.delete()
        messages.success(request, f'删除成功: {name}')
        return redirect('test_users_list')

    return render(request, 'test_manager/tester/tester_confirm_delete.html', {'tester': tester})


@login_required
@require_POST
def tester_change_status(request, pk):
    """测试人员状态切换（仅超级管理员）"""
    if not request.user.is_superuser:
        return JsonResponse({'success': False, 'message': '权限不足'}, status=403)

    try:
        tester = User.objects.get(pk=pk)
        data = json.loads(request.body)
        is_active = bool(data.get('is_active', False))

        if tester == request.user and not is_active:
            return JsonResponse({'success': False, 'message': '不能禁用自己的账号'})
        if tester.is_superuser and not is_active:
            return JsonResponse({'success': False, 'message': '不能禁用管理员账号'})

        # is_staff 是独立的后台访问权限，不能随启停状态自动授予
        tester.is_active = is_active
        tester.save(update_fields=['is_active'])

        return JsonResponse({
            'success': True,
            'message': f'账号已{"启用" if is_active else "禁用"}',
            'is_active': is_active
        })

    except User.DoesNotExist:
        return JsonResponse({'success': False, 'message': '测试人员不存在'}, status=404)
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({'success': False, 'message': '无效的请求数据'}, status=400)
