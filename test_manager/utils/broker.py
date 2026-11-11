import threading
import time

from celery import current_app

BROKER_SOCKET_TIMEOUT = 2.0


class BrokerUnavailable(RuntimeError):
    """消息中间件在限定时间内无响应。"""


def _new_connection():
    connection = current_app.connection_for_write()
    options = dict(getattr(connection, 'transport_options', None) or {})
    options.update(
        socket_timeout=BROKER_SOCKET_TIMEOUT,
        socket_connect_timeout=BROKER_SOCKET_TIMEOUT,
    )
    connection.transport_options = options
    return connection


def bounded_inspect(timeout=1.0):
    """带 socket 超时的 inspect，broker 无响应时由 redis 客户端抛错而不是永久阻塞。"""
    return current_app.control.inspect(connection=_new_connection(), timeout=timeout)


def call_with_deadline(fn, timeout):
    """在后台线程执行 fn；超过 timeout 秒未完成则抛 BrokerUnavailable。"""
    return call_all_with_deadline([fn], timeout)[0]


def call_all_with_deadline(calls, timeout):
    """并发执行多个调用并等待全部完成；超时抛 BrokerUnavailable，任一调用抛错则原样抛出。"""
    results = [None] * len(calls)
    errors = [None] * len(calls)
    finished = [threading.Event() for _ in calls]

    def runner(index, fn):
        try:
            results[index] = fn()
        except BaseException as exc:  # aqg: top-level boundary
            errors[index] = exc
        finally:
            finished[index].set()

    for index, fn in enumerate(calls):
        threading.Thread(target=runner, args=(index, fn), daemon=True).start()

    deadline = time.monotonic() + timeout
    for event in finished:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not event.wait(remaining):
            raise BrokerUnavailable(f'broker 在 {timeout:g}s 内无响应')

    for error in errors:
        if error is not None:
            raise error
    return results
