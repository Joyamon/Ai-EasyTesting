import warnings

from django.contrib.auth.models import User
from django.core.paginator import UnorderedObjectListWarning
from django.test import RequestFactory, TestCase

from test_manager.model.models import Environment, Project
from test_manager.views.common import get_per_page, paginate_queryset


class PaginateQuerysetTests(TestCase):
    def setUp(self):
        self.request = RequestFactory().get('/')
        user = User.objects.create_user(username='pagination-user', password='pass12345')
        project = Project.objects.create(name='分页项目', created_by=user)
        Environment.objects.create(name='beta', project=project, base_url='https://beta.example.com')
        Environment.objects.create(name='alpha', project=project, base_url='https://alpha.example.com')

    def test_unordered_queryset_gets_deterministic_order(self):
        queryset = Environment.objects.all()
        self.assertFalse(queryset.ordered)

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            page = paginate_queryset(self.request, queryset, per_page=10)

        self.assertFalse(
            any(issubclass(warning.category, UnorderedObjectListWarning) for warning in caught)
        )
        names = [environment.name for environment in page.object_list]
        self.assertEqual(names, ['beta', 'alpha'])

    def test_explicit_ordering_is_preserved(self):
        queryset = Environment.objects.order_by('name')

        page = paginate_queryset(self.request, queryset, per_page=10)

        names = [environment.name for environment in page.object_list]
        self.assertEqual(names, ['alpha', 'beta'])

    def test_per_page_query_param_overrides_default(self):
        request = RequestFactory().get('/', {'per_page': '25'})

        page = paginate_queryset(request, Environment.objects.all(), per_page=10)

        self.assertEqual(page.paginator.per_page, 25)

    def test_invalid_per_page_falls_back_to_default(self):
        for raw in ('abc', '0', '-5', ''):
            request = RequestFactory().get('/', {'per_page': raw})
            self.assertEqual(get_per_page(request, default=10), 10, raw)

    def test_per_page_is_clamped_to_maximum(self):
        request = RequestFactory().get('/', {'per_page': '500'})

        self.assertEqual(get_per_page(request, default=10), 100)
