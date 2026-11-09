"""
数据库连接管理视图
支持多种数据库类型的连接配置、测试、查询等功能
"""
import json
import re
import time
from django.http import Http404, JsonResponse
from django.shortcuts import render, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone
from django.db.models import Q

from test_manager.model.db_models import DatabaseConnection
from test_manager.utils.db import connect_mysql, connect_mysql_page, get_or_create_pool
from test_manager.forms import DatabaseConnectionForm


def _get_owned_connection(request, pk):
    """只允许访问自己创建的连接，超级管理员可访问全部"""
    queryset = DatabaseConnection.objects.all()
    if not request.user.is_superuser:
        queryset = queryset.filter(created_by=request.user)
    return get_object_or_404(queryset, pk=pk)


@login_required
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
                conns = DatabaseConnection.objects.all()
                if not request.user.is_superuser:
                    conns = conns.filter(created_by=request.user)
                conn = conns.get(id=connection_id)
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

        # 写操作权限由服务端决定，不能由客户端参数直接放开
        allow_write = bool(data.get('allow_write', False)) and request.user.is_superuser
        sql_lower = sql.lower()

        # 只允许 SELECT 查询（除非超级管理员明确开启写操作）
        if not allow_write:
            dangerous_pattern = r'\b(drop|delete|truncate|alter|create|update|insert|replace)\b'
            if re.search(dangerous_pattern, sql_lower):
                return JsonResponse({
                    'success': False,
                    'error': '为保证安全，默认只允许 SELECT 查询。如需执行写操作，请勾选"允许写操作"选项。'
                }, status=400)

            if not re.match(r'^\s*select\s+', sql_lower):
                return JsonResponse({'success': False, 'error': '只允许 SELECT 查询语句'}, status=400)

        # 分页参数
        page = max(int(data.get('page', 1)), 1)
        page_size = int(data.get('page_size', 500))
        page_size = min(max(page_size, 1), 2000)  # 单页 1-2000 行

        # 执行查询：只读查询在数据库侧分页，写操作保持原样
        start_time = time.time()
        if allow_write:
            df = connect_mysql(sql, **connection_info)
            total_count = len(df)
            df_page = df
        else:
            df_page, total_count = connect_mysql_page(
                sql, page=page, page_size=page_size, **connection_info,
            )
        query_time = int((time.time() - start_time) * 1000)

        total_pages = max(1, (total_count + page_size - 1) // page_size)

        # 更新连接的最后连接时间
        if connection_id:
            try:
                conn.last_connected_at = timezone.now()
                conn.save(update_fields=['last_connected_at'])
            except Exception:
                pass  # 忽略更新时间失败

        return JsonResponse({
            'success': True,
            'data': df_page.to_dict(orient='records'),
            'query_time': query_time,
            'row_count': total_count,
            'page': page,
            'page_size': page_size,
            'total_pages': total_pages,
            'has_more': page < total_pages,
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
        conn = _get_owned_connection(request, pk)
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
                # 只返回是否已配置，避免暴露服务器文件路径
                'ssl_ca': '********' if conn.ssl_ca else '',
                'ssl_cert': '********' if conn.ssl_cert else '',
                'ssl_key': '********' if conn.ssl_key else '',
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
        conn = _get_owned_connection(request, pk)
        data = json.loads(request.body)

        # 详情接口返回的是掩码；提交掩码或空值时保留原有证书路径
        for field in ('ssl_ca', 'ssl_cert', 'ssl_key'):
            if data.get(field) in (None, '', '********'):
                data[field] = getattr(conn, field)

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
        conn = _get_owned_connection(request, pk)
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
        conn = _get_owned_connection(request, pk)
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
        conn = _get_owned_connection(request, pk)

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
        original = _get_owned_connection(request, pk)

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


@login_required
@require_http_methods(["POST"])
def db_execute_batch(request):
    """
    批量执行多条 SQL 语句
    将多条以分号分隔的 SQL 语句逐条执行，返回每条语句的执行结果和整体统计信息
    """
    try:
        data = json.loads(request.body)
        sqls_raw = data.get('sqls', '').strip()
        # 写操作权限由服务端决定，不能由客户端参数直接放开
        allow_write = bool(data.get('allow_write', False)) and request.user.is_superuser
        connection_id = data.get('connection_id')

        if not sqls_raw:
            return JsonResponse({'success': False, 'error': 'SQL 语句不能为空'}, status=400)

        if not connection_id:
            return JsonResponse({'success': False, 'error': '请先选择数据库连接'}, status=400)

        try:
            connection_id = int(connection_id)
        except (TypeError, ValueError):
            return JsonResponse({'success': False, 'error': '无效的连接ID'}, status=400)

        try:
            conn = _get_owned_connection(request, connection_id)
            connection_info = conn.get_connection_params()
        except Http404:
            return JsonResponse({'success': False, 'error': '连接不存在'}, status=404)

        # 分割 SQL 语句
        sql_statements = _split_sql_statements(sqls_raw)
        if not sql_statements:
            return JsonResponse({'success': False, 'error': '未找到有效的 SQL 语句'}, status=400)

        # 安全检查
        dangerous_pattern = r'\b(drop|delete|truncate|alter|create|update|insert|replace)\b'
        if not allow_write:
            for stmt in sql_statements:
                stmt_lower = stmt.lower().strip()
                if re.search(dangerous_pattern, stmt_lower):
                    return JsonResponse({
                        'success': False,
                        'error': '包含写操作语句，请勾选"允许写操作"后重试'
                    }, status=400)
                if not re.match(r'^\s*select\s+', stmt_lower):
                    return JsonResponse({
                        'success': False,
                        'error': '只允许 SELECT 查询。如需执行写操作，请勾选"允许写操作"选项。'
                    }, status=400)

        # 逐条执行
        results = []
        total_start = time.time()
        success_count = 0
        error_count = 0

        for idx, stmt in enumerate(sql_statements, 1):
            item = {
                'index': idx,
                'sql': stmt,
                'success': False,
                'data': [],
                'row_count': 0,
                'query_time': 0,
                'error': None,
                'affected_rows': 0,
            }
            try:
                start_time = time.time()
                if re.match(r'^\s*select\s+', stmt.lower()):
                    df, row_count = connect_mysql_page(
                        stmt, page=1, page_size=500, **connection_info,
                    )
                else:
                    df = connect_mysql(stmt, **connection_info)
                    row_count = len(df)
                query_time = int((time.time() - start_time) * 1000)
                item['success'] = True
                item['query_time'] = query_time
                if df is not None and len(df) > 0:
                    item['data'] = df.to_dict(orient='records')
                item['row_count'] = row_count
                success_count += 1
            except Exception as e:
                item['error'] = str(e)
                error_count += 1
            results.append(item)

        total_time = int((time.time() - total_start) * 1000)

        try:
            conn.last_connected_at = timezone.now()
            conn.save(update_fields=['last_connected_at'])
        except Exception:
            pass

        return JsonResponse({
            'success': True,
            'results': results,
            'total': len(results),
            'success_count': success_count,
            'error_count': error_count,
            'total_time': total_time,
        })

    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': '无效的 JSON 格式'}, status=400)
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


def _split_sql_statements(sql_text):
    """
    将多条 SQL 文本按分号拆分为独立语句列表
    正确处理字符串字面量、单行注释、多行注释中的分号
    """
    statements = []
    current = []
    i = 0
    n = len(sql_text)
    in_single_quote = False
    in_double_quote = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = sql_text[i]

        # 多行注释开始 /*
        if (not in_single_quote and not in_double_quote
                and not in_line_comment and not in_block_comment
                and ch == '/' and i + 1 < n and sql_text[i + 1] == '*'):
            in_block_comment = True
            current.append(ch)
            i += 1
            current.append(sql_text[i])
            i += 1
            continue

        # 多行注释结束 */
        if in_block_comment:
            if ch == '*' and i + 1 < n and sql_text[i + 1] == '/':
                in_block_comment = False
                current.append(ch)
                i += 1
                current.append(sql_text[i])
            else:
                current.append(ch)
            i += 1
            continue

        # 单行注释 -- 或 #
        if (not in_single_quote and not in_double_quote and not in_line_comment
                and ((ch == '-' and i + 1 < n and sql_text[i + 1] == '-') or ch == '#')):
            in_line_comment = True
            current.append(ch)
            i += 1
            continue

        # 单行注释结束（换行）
        if in_line_comment:
            if ch == '\n':
                in_line_comment = False
            current.append(ch)
            i += 1
            continue

        # 单引号字符串
        if ch == "'" and not in_double_quote:
            in_single_quote = not in_single_quote
            current.append(ch)
            i += 1
            continue

        # 双引号字符串
        if ch == '"' and not in_single_quote:
            in_double_quote = not in_double_quote
            current.append(ch)
            i += 1
            continue

        # 语句分隔符 ;
        if ch == ';' and not in_single_quote and not in_double_quote:
            stmt = ''.join(current).strip()
            # 去注释后判断是否为空语句
            cleaned = re.sub(r'--[^\n]*', '', stmt)
            cleaned = re.sub(r'#[^\n]*', '', cleaned)
            cleaned = re.sub(r'/\*.*?\*/', '', cleaned, flags=re.DOTALL).strip()
            if cleaned:
                statements.append(stmt)
            current = []
            i += 1
            continue

        current.append(ch)
        i += 1

    # 处理最后一条无分号的语句
    if current:
        stmt = ''.join(current).strip()
        cleaned = re.sub(r'--[^\n]*', '', stmt)
        cleaned = re.sub(r'#[^\n]*', '', cleaned)
        cleaned = re.sub(r'/\*.*?\*/', '', cleaned, flags=re.DOTALL).strip()
        if cleaned:
            statements.append(stmt)

    return statements
