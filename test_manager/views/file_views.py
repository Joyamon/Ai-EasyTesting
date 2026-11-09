import os
import uuid

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST

MAX_UPLOAD_SIZE = 20 * 1024 * 1024
BLOCKED_EXTENSIONS = {
    '.exe', '.bat', '.cmd', '.com', '.msi', '.sh', '.bash', '.ps1',
    '.php', '.jsp', '.asp', '.aspx', '.py', '.rb', '.pl', '.jar', '.war',
    '.html', '.htm', '.svg', '.js',
}


@login_required
@require_POST
def upload_file(request):
    """文件上传接口（仅登录用户，保存到 MEDIA_ROOT/uploads）"""
    uploaded_file = request.FILES.get('file')
    if uploaded_file is None:
        return JsonResponse({'success': False, 'message': '未找到上传文件'}, status=400)

    if uploaded_file.size > MAX_UPLOAD_SIZE:
        return JsonResponse({'success': False, 'message': '文件超过 20MB 限制'}, status=413)

    file_ext = os.path.splitext(uploaded_file.name)[1].lower()
    if file_ext in BLOCKED_EXTENSIONS:
        return JsonResponse({'success': False, 'message': '不支持的文件类型'}, status=400)

    unique_filename = f"{uuid.uuid4().hex}{file_ext}"
    upload_dir = os.path.join(settings.MEDIA_ROOT, 'uploads')
    os.makedirs(upload_dir, exist_ok=True)
    file_path = os.path.join(upload_dir, unique_filename)

    try:
        with open(file_path, 'wb+') as destination:
            for chunk in uploaded_file.chunks():
                destination.write(chunk)
    except OSError:
        return JsonResponse({'success': False, 'message': '文件上传失败'}, status=500)

    file_url = f"{settings.MEDIA_URL.rstrip('/')}/uploads/{unique_filename}"
    return JsonResponse({
        'success': True,
        'file_id': unique_filename,
        'file_name': uploaded_file.name,
        'file_path': file_path,
        'file_url': file_url,
        'file_size': uploaded_file.size,
        'content_type': uploaded_file.content_type,
        'message': '文件上传成功'
    })
