import hashlib
import hmac
import json
import logging
import pymysql
import pandas as pd
from collections import OrderedDict
from dbutils.pooled_db import PooledDB
from contextlib import contextmanager
from typing import Dict, Any, List, Tuple
import threading

from django.conf import settings

logger = logging.getLogger(__name__)

# 全局连接池字典，按配置存储不同的连接池（LRU 上限，避免长期运行后无限增长）
_connection_pools: "OrderedDict[str, PooledDB]" = OrderedDict()
_pool_lock = threading.Lock()
MAX_POOLS = 32


def create_pool_key(**kwargs) -> str:
    """生成连接池的唯一键（HMAC 摘要，避免键中出现明文密码）"""
    # 移除可能变化的参数
    pool_kwargs = kwargs.copy()
    pool_kwargs.pop('cursorclass', None)
    pool_kwargs.pop('autocommit', None)

    # 按字母顺序排序确保一致性
    sorted_items = sorted(pool_kwargs.items(), key=lambda item: item[0])
    payload = json.dumps(sorted_items, default=str, ensure_ascii=False)
    return hmac.new(
        settings.SECRET_KEY.encode('utf-8'),
        payload.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()


def get_or_create_pool(**kwargs) -> PooledDB:
    """获取或创建连接池"""
    pool_key = create_pool_key(**kwargs)
    evicted_pools = []

    with _pool_lock:
        pool = _connection_pools.get(pool_key)
        if pool is not None:
            _connection_pools.move_to_end(pool_key)
        else:
            # 设置连接池参数
            pool_kwargs = {
                'creator': pymysql,
                'mincached': 2,  # 启动时开启的空连接数量
                'maxcached': 5,  # 连接池最大空闲连接数
                'maxshared': 3,  # 最大共享连接数
                'maxconnections': 20,  # 最大连接数
                'blocking': True,  # 连接数达到最大时是否阻塞等待
                'maxusage': 100,  # 单个连接最多重复使用次数
                'setsession': [],  # 开始会话前执行的命令列表
                'ping': 1,  # 检查连接是否可用的频率 (0=从不, 1=查询时, 2=创建时, 4=执行时, 7=总是)
                'host': kwargs.get('host', 'localhost'),
                'port': kwargs.get('port', 3306),
                'user': kwargs.get('user', 'root'),
                'password': kwargs.get('password', ''),
                'database': kwargs.get('database', ''),
                'charset': kwargs.get('charset', 'utf8mb4'),
                'cursorclass': kwargs.get('cursorclass', pymysql.cursors.DictCursor),
                'autocommit': kwargs.get('autocommit', True)
            }

            # 移除None值
            pool_kwargs = {k: v for k, v in pool_kwargs.items() if v is not None}

            # 创建连接池
            pool = PooledDB(**pool_kwargs)
            _connection_pools[pool_key] = pool
            while len(_connection_pools) > MAX_POOLS:
                _, old_pool = _connection_pools.popitem(last=False)
                evicted_pools.append(old_pool)

    for old_pool in evicted_pools:
        try:
            old_pool.close()
        except Exception:  # aqg: top-level boundary
            logger.warning("关闭被淘汰的数据库连接池失败", exc_info=True)

    return pool


def invalidate_pool(**kwargs) -> bool:
    """移除并关闭指定配置对应的连接池，返回是否存在可关闭的连接池。"""
    pool_key = create_pool_key(**kwargs)
    with _pool_lock:
        pool = _connection_pools.pop(pool_key, None)

    if pool is None:
        return False
    try:
        pool.close()
    except Exception:  # aqg: top-level boundary
        logger.warning("关闭数据库连接池失败", exc_info=True)
    return True


@contextmanager
def get_connection_from_pool(**kwargs):
    """从连接池获取连接的上下文管理器"""
    pool = get_or_create_pool(**kwargs)
    connection = pool.connection()

    try:
        yield connection
    finally:
        connection.close()  # 实际是归还连接到池中


def connect_mysql(sql: str, *args, **kwargs) -> pd.DataFrame:
    """
    连接数据库（使用连接池优化）
    :param sql: SQL语句
    :param args: SQL参数
    :param kwargs: 数据库连接参数
    :return: DataFrame结果
    """
    try:
        with get_connection_from_pool(**kwargs) as conn:
            with conn.cursor() as cursor:
                cursor.execute(sql, args if args else None)

                if cursor.description:  # 有返回结果（SELECT等）
                    results = cursor.fetchall()

                    # 处理不同类型的游标
                    if isinstance(cursor, pymysql.cursors.DictCursor):
                        # 字典游标直接转换为DataFrame
                        df = pd.DataFrame(results)
                    else:
                        # 普通游标需要获取列名
                        columns = [i[0] for i in cursor.description]
                        df = pd.DataFrame(results, columns=columns)
                else:
                    # 无返回结果（INSERT、UPDATE、DELETE等）
                    conn.commit()
                    df = pd.DataFrame({'影响行数': [cursor.rowcount]})

                return df

    except Exception as e:
        logger.exception("Database error: %s", e)
        raise


def _strip_sql_terminator(sql: str) -> str:
    return sql.strip().rstrip(';').strip()


def connect_mysql_page(sql: str, page: int = 1, page_size: int = 500,
                       **kwargs) -> Tuple[pd.DataFrame, int]:
    """分页执行查询，返回当前页 DataFrame 与总行数。

    通过把原查询包成派生表并追加 LIMIT/OFFSET，避免一次性拉取全部结果。
    """
    base_sql = _strip_sql_terminator(sql)
    count_sql = f"SELECT COUNT(*) AS total FROM ({base_sql}) AS _easy_count"
    page_sql = f"SELECT * FROM ({base_sql}) AS _easy_page LIMIT %s OFFSET %s"

    page = max(int(page), 1)
    page_size = max(int(page_size), 1)
    offset = (page - 1) * page_size

    with get_connection_from_pool(**kwargs) as conn:
        with conn.cursor() as cursor:
            cursor.execute(count_sql)
            row = cursor.fetchone()
            if isinstance(row, dict):
                total = next(iter(row.values()), 0)
            else:
                total = row[0] if row else 0

        with conn.cursor() as cursor:
            cursor.execute(page_sql, (page_size, offset))
            results = cursor.fetchall()
            columns = [item[0] for item in cursor.description] if cursor.description else []

    df = pd.DataFrame(results, columns=columns)
    return df, int(total or 0)


# 批量查询版本（提高性能）
def batch_connect_mysql(queries: List[Dict[str, Any]], **kwargs) -> Dict[str, pd.DataFrame]:
    """
    批量执行多个查询
    :param queries: 查询列表，每个元素为包含'sql'和'args'的字典
    :param kwargs: 数据库连接参数
    :return: 包含所有查询结果的字典
    """
    results = {}

    with get_connection_from_pool(**kwargs) as conn:
        for query in queries:
            sql = query.get('sql')
            args = query.get('args', ())
            name = query.get('name', f'query_{len(results)}')

            with conn.cursor() as cursor:
                cursor.execute(sql, args)

                if cursor.description:
                    results_list = cursor.fetchall()

                    if isinstance(cursor, pymysql.cursors.DictCursor):
                        df = pd.DataFrame(results_list)
                    else:
                        columns = [i[0] for i in cursor.description]
                        df = pd.DataFrame(results_list, columns=columns)
                else:
                    conn.commit()
                    df = pd.DataFrame({'影响行数': [cursor.rowcount]})

                results[name] = df

    return results


# 带事务支持的版本
def connect_mysql_transaction(sql: str, *args, **kwargs) -> pd.DataFrame:
    """
    带事务支持的数据库连接
    :param sql: SQL语句
    :param args: SQL参数
    :param kwargs: 数据库连接参数
    :return: DataFrame结果
    """
    with get_connection_from_pool(**kwargs) as conn:
        try:
            # 开始事务
            conn.begin()

            with conn.cursor() as cursor:
                cursor.execute(sql, args if args else None)

                if cursor.description:
                    results = cursor.fetchall()

                    if isinstance(cursor, pymysql.cursors.DictCursor):
                        df = pd.DataFrame(results)
                    else:
                        columns = [i[0] for i in cursor.description]
                        df = pd.DataFrame(results, columns=columns)
                else:
                    df = pd.DataFrame({'影响行数': [cursor.rowcount]})

            # 提交事务
            conn.commit()
            return df

        except Exception as e:
            # 回滚事务
            conn.rollback()
            logger.exception("回滚错误: %s", e)
            raise


