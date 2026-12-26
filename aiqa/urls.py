from pathlib import Path

from django.contrib import admin
from django.http import FileResponse, JsonResponse
from django.urls import include, path
from django.views.static import serve

DIST_DIR = Path(__file__).resolve().parent.parent / 'frontend' / 'dist'


def health(request):
    return JsonResponse({'status': 'ok', 'service': 'ai-easytesting'})


def console(request, asset_path=''):
    """托管 Vue 控制台构建产物；未构建时给出明确提示，不静默返回空白页。"""
    if asset_path:
        return serve(request, asset_path, document_root=str(DIST_DIR))
    index = DIST_DIR / 'index.html'
    if not index.is_file():
        return JsonResponse({'error': '前端未构建，请先执行 cd frontend && npm run build'}, status=503)
    return FileResponse(index.open('rb'))


urlpatterns = [
    path('admin/', admin.site.urls),
    path('health/', health, name='health'),
    path('api/v1/', include('api.urls')),
    path('', console, name='console'),
    path('<path:asset_path>', console, name='console-assets'),
]
