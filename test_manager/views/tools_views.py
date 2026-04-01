"""
数据库连接管理视图
支持多种数据库类型的连接配置、测试、查询等功能
"""
import json
import re
import time
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone
from django.db.models import Q

from test_manager.model.db_models import DatabaseConnection
from test_manager.utils.db import connect_mysql, get_or_create_pool
from test_manager.forms import DatabaseConnectionForm


def tools(request):
    """工具首页"""
    return render(request, 'test_manager/tools.html')


@login_required
def con_db(request):
    """
    数据库连接管理页面
    GET: 显示连接管理页面
    POST: 执行查询
    """
    if request.method == 'GET':
        # 获取用户的数据库连接列表
        connections = DatabaseConnection.objects.filter(
            Q(created_by=request.user) | Q(created_by__isnull=True)
        ).order_by('-is_default', '-updated_at')

        context = {
            'connections': connections,
        }
        return render(request, 'db/con_db.html', context)

    elif request.method == 'POST':
        # 处理查询请求
        return _execute_query(request)


def _execute_query(request):
    """
    执行 SQL 查询
    支持两种模式：
    1. 使用保存的连接（通过 connection_id）
    2. 使用临时连接参数
    """
    try:
        data = json.loads(request.body)
        sql = data.get('sql', '').strip()

        if not sql:
            return JsonResponse({'success': False, 'error': 'SQL 语句不能为空'}, status=400)

        # 获取连接配置
        connection_id = data.get('connection_id')
        connection_info = None

        if connection_id:
            # 使用保存的连接
            try:
                conn = DatabaseConnection.objects.get(id=connection_id)
                connection_info = conn.get_connection_params()
            except DatabaseConnection.DoesNotExist:
                return JsonResponse({'success': False, 'error': '连接不存在'}, status=404)
        else:
            # 使用临时连接参数
            connection_info = {
                'host': data.get('host', 'localhost'),
                'port': int(data.get('port', 3306)),
                'user': data.get('user', ''),
                'password': data.get('password', ''),
                'database': data.get('database', ''),
                'charset': data.get('charset', 'utf8mb4'),
            }

        # 安全检查 - 可以配置是否允许写操作
        allow_write = data.get('allow_write', False)
        sql_lower = sql.lower()

        # 只允许 SELECT 查询（除非明确开启写操作）
        if not allow_write:
            dangerous_keywords = ['drop', 'delete', 'truncate', 'alter', 'create', 'update', 'insert', 'replace']
            if any(keyword in sql_lower for keyword in dangerous_keywords):
                return JsonResponse({
                    'success': False,
                    'error': '为保证安全，默认只允许 SELECT 查询。如需执行写操作，请勾选"允许写操作"选项。'
                }, status=400)

            if not re.match(r'^\s*select\s+', sql_lower):
                return JsonResponse({'success': False, 'error': '只允许 SELECT 查询语句'}, status=400)

        # 执行查询
        start_time = time.time()
        df = connect_mysql(sql, **connection_info)
        query_time = int((time.time() - start_time) * 1000)

        # 更新连接的最后连接时间
        if connection_id:
            try:
                conn.last_connected_at = timezone.now()
                conn.save(update_fields=['last_connected_at'])
            except Exception:
                pass  # 忽略更新时间失败

        return JsonResponse({
            'success': True,
            'data': df.to_dict(orient='records'),
            'query_time': query_time,
            'row_count': len(df),
        })

    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': '无效的 JSON 格式'}, status=400)
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@require_http_methods(["GET"])
def db_connection_list(request):
    """
    获取数据库连接列表
    """
    connections = DatabaseConnection.objects.filter(
        Q(created_by=request.user) | Q(created_by__isnull=True)
    ).order_by('-is_default', '-updated_at')

    data = [{
        'id': conn.id,
        'name': conn.name,
        'db_type': conn.db_type,
        'db_type_display': conn.get_db_type_display(),
        'host': conn.host,
        'port': conn.port,
        'database': conn.database,
        'is_default': conn.is_default,
        'is_active': conn.is_active,
        'description': conn.description,
        'last_tested_at': conn.last_tested_at.isoformat() if conn.last_tested_at else None,
        'last_connected_at': conn.last_connected_at.isoformat() if conn.last_connected_at else None,
    } for conn in connections]

    return JsonResponse({'success': True, 'data': data})


@login_required
@require_http_methods(["POST"])
def db_connection_create(request):
    """
    创建新的数据库连接
    """
    try:
        data = json.loads(request.body)

        form = DatabaseConnectionForm(data)
        if form.is_valid():
            connection = form.save(commit=False)
            connection.created_by = request.user
            connection.save()

            return JsonResponse({
                'success': True,
                'message': '连接创建成功',
                'data': {
                    'id': connection.id,
                    'name': connection.name,
                    'db_type': connection.db_type,
                }
            })
        else:
            errors = {field: errors[0] if errors else 'Invalid' for field, errors in form.errors.items()}
            return JsonResponse({'success': False, 'error': errors}, status=400)

    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': '无效的 JSON 格式'}, status=400)


@login_required
@require_http_methods(["GET"])
def db_connection_detail(request, pk):
    """
    获取连接详情
    """
    try:
        conn = get_object_or_404(DatabaseConnection, pk=pk)
        return JsonResponse({
            'success': True,
            'data': {
                'id': conn.id,
                'name': conn.name,
                'db_type': conn.db_type,
                'db_type_display': conn.get_db_type_display(),
                'host': conn.host,
                'port': conn.port,
                'username': conn.username,
                'password_masked': '********',  # 不返回真实密码
                'database': conn.database,
                'charset': conn.charset,
                'ssl_enabled': conn.ssl_enabled,
                'ssl_ca': conn.ssl_ca,
                'ssl_cert': conn.ssl_cert,
                'ssl_key': conn.ssl_key,
                'connection_timeout': conn.connection_timeout,
                'query_timeout': conn.query_timeout,
                'description': conn.description,
                'is_default': conn.is_default,
                'is_active': conn.is_active,
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@require_http_methods(["PUT"])
def db_connection_update(request, pk):
    """
    更新数据库连接
    """
    try:
        conn = get_object_or_404(DatabaseConnection, pk=pk)
        data = json.loads(request.body)

        form = DatabaseConnectionForm(data, instance=conn)
        if form.is_valid():
            connection = form.save()
            return JsonResponse({
                'success': True,
                'message': '连接更新成功',
                'data': {
                    'id': connection.id,
                    'name': connection.name,
                    'db_type': connection.db_type,
                }
            })
        else:
            errors = {field: errors[0] if errors else 'Invalid' for field, errors in form.errors.items()}
            return JsonResponse({'success': False, 'error': errors}, status=400)

    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': '无效的 JSON 格式'}, status=400)


@login_required
@require_http_methods(["DELETE"])
def db_connection_delete(request, pk):
    """
    删除数据库连接
    """
    try:
        conn = get_object_or_404(DatabaseConnection, pk=pk)
        conn.delete()
        return JsonResponse({'success': True, 'message': '连接已删除'})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@require_http_methods(["POST"])
def db_connection_test(request, pk):
    """
    测试数据库连接
    """
    try:
        conn = get_object_or_404(DatabaseConnection, pk=pk)
        params = conn.get_connection_params()

        # 简单查询测试连接
        start_time = time.time()
        df = connect_mysql("SELECT 1 AS test", **params)
        connect_time = int((time.time() - start_time) * 1000)

        # 更新最后测试时间
        conn.last_tested_at = timezone.now()
        conn.save(update_fields=['last_tested_at'])

        return JsonResponse({
            'success': True,
            'message': '连接成功',
            'connect_time': connect_time,
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': f'连接失败: {str(e)}'
        }, status=400)


@login_required
@require_http_methods(["POST"])
def db_connection_test_new(request):
    """
    测试新建连接的连通性（在保存前测试）
    """
    try:
        data = json.loads(request.body)

        connection_info = {
            'host': data.get('host', 'localhost'),
            'port': int(data.get('port', 3306)),
            'user': data.get('username', ''),
            'password': data.get('password', ''),
            'database': data.get('database', ''),
            'charset': data.get('charset', 'utf8mb4'),
        }

        start_time = time.time()
        df = connect_mysql("SELECT 1 AS test", **connection_info)
        connect_time = int((time.time() - start_time) * 1000)

        return JsonResponse({
            'success': True,
            'message': '连接成功',
            'connect_time': connect_time,
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': f'连接失败: {str(e)}'
        }, status=400)


@login_required
@require_http_methods(["POST"])
def db_connection_set_default(request, pk):
    """
    设置默认连接
    """
    try:
        conn = get_object_or_404(DatabaseConnection, pk=pk)

        # 取消其他默认连接
        DatabaseConnection.objects.filter(
            Q(created_by=request.user) | Q(created_by__isnull=True),
            is_default=True
        ).exclude(pk=pk).update(is_default=False)

        # 设置当前为默认
        conn.is_default = True
        conn.save()

        return JsonResponse({'success': True, 'message': '已设为默认连接'})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@require_http_methods(["POST"])
def db_connection_duplicate(request, pk):
    """
    复制连接
    """
    try:
        original = get_object_or_404(DatabaseConnection, pk=pk)

        # 创建副本
        new_conn = DatabaseConnection(
            name=f"{original.name} (副本)",
            db_type=original.db_type,
            host=original.host,
            port=original.port,
            username=original.username,
            password=original.password,  # 密码已加密存储
            database=original.database,
            charset=original.charset,
            ssl_enabled=original.ssl_enabled,
            ssl_ca=original.ssl_ca,
            ssl_cert=original.ssl_cert,
            ssl_key=original.ssl_key,
            connection_timeout=original.connection_timeout,
            query_timeout=original.query_timeout,
            description=original.description,
            is_default=False,
            created_by=request.user,
        )
        new_conn.save()

        return JsonResponse({
            'success': True,
            'message': '连接已复制',
            'data': {
                'id': new_conn.id,
                'name': new_conn.name,
            }
        })
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)
