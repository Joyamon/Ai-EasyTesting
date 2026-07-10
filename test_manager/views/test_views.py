"""验证码测试页面——生成随机验证码图片供 UI 自动化测试"""
import io
import random
import string
from django.http import HttpResponse
from django.shortcuts import render


def ui_test_page(request):
    return render(request, "test/ui.html")


def captcha_test_page(request):
    return render(request, "test/captcha_test.html")


def captcha_image(request):
    """生成随机 4 位数字字母验证码 PNG 图片"""
    from PIL import Image, ImageDraw, ImageFont

    chars = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))

    # 存入 session 以便校验
    request.session['captcha_code'] = chars

    w, h = 160, 60
    img = Image.new('RGB', (w, h), (245, 245, 245))
    draw = ImageDraw.Draw(img)

    # 干扰线
    for _ in range(5):
        x1, y1 = random.randint(0, w), random.randint(0, h)
        x2, y2 = random.randint(0, w), random.randint(0, h)
        draw.line([(x1, y1), (x2, y2)], fill=(180, 180, 180), width=2)

    # 噪点
    for _ in range(100):
        x, y = random.randint(0, w), random.randint(0, h)
        draw.point((x, y), fill=(200, 200, 200))

    # 文字
    font_size = 32
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", font_size)
    except (IOError, OSError):
        font = ImageFont.load_default()

    x_offset = 15
    for ch in chars:
        y_offset = random.randint(5, 15)
        color = (random.randint(30, 100), random.randint(30, 100), random.randint(30, 100))
        draw.text((x_offset, y_offset), ch, fill=color, font=font)
        x_offset += random.randint(28, 32)

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)

    return HttpResponse(buf.getvalue(), content_type='image/png')


def captcha_verify(request):
    """校验验证码"""
    if request.method == 'POST':
        import json
        data = json.loads(request.body)
        user_input = data.get('code', '')
        correct = request.session.get('captcha_code', '')
        if user_input.upper() == correct:
            return HttpResponse('{"success": true}', content_type='application/json')
        else:
            return HttpResponse('{"success": false}', content_type='application/json')
    return HttpResponse('{"success": false}', content_type='application/json')
