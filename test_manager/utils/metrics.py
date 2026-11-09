"""UI 性能指标映射工具。"""


def _first_present(metrics, *keys):
    for key in keys:
        if key in metrics and metrics[key] is not None:
            return metrics[key]
    return None


def apply_ui_page_metrics(ui_result, page_metrics):
    """将驱动返回的性能数据写入 UI 测试结果对象（不保存）。

    驱动返回 pageLoadTime / fcp / lcp，历史数据使用 snake_case 键；两种都支持。
    """
    ui_result.page_load_time = _first_present(page_metrics, 'page_load_time', 'pageLoadTime')
    ui_result.first_contentful_paint = _first_present(
        page_metrics, 'first_contentful_paint', 'firstContentfulPaint', 'fcp',
    )
    ui_result.largest_contentful_paint = _first_present(
        page_metrics, 'largest_contentful_paint', 'largestContentfulPaint', 'lcp',
    )
    return ui_result
