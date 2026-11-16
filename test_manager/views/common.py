from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger

PER_PAGE_MIN = 1
PER_PAGE_MAX = 100


def get_per_page(request, default=10):
    """读取每页条数，非法值回退默认值，并夹取到 [1, 100]。"""
    raw = request.GET.get('per_page')
    if raw in (None, ''):
        return default

    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default

    if value < PER_PAGE_MIN:
        return default
    return min(value, PER_PAGE_MAX)


def paginate_queryset(request, queryset, per_page=10):
    per_page = get_per_page(request, default=per_page)
    page = request.GET.get('page', 1)
    if not queryset.ordered:
        queryset = queryset.order_by('pk')
    paginator = Paginator(queryset, per_page)

    try:
        paginated_queryset = paginator.page(page)
    except PageNotAnInteger:
        paginated_queryset = paginator.page(1)
    except EmptyPage:
        paginated_queryset = paginator.page(paginator.num_pages)

    return paginated_queryset
