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

    chars = ''.join(random.choices(string.digits, k=4))

    # 存入 session 以便校验
    request.session['captcha_code'] = chars

    w, h = 160, 60
    img = Image.new('RGB', (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    # 淡干扰线（少一些，ddddocr 对浅干扰更鲁棒）
    for _ in range(3):
        x1, y1 = random.randint(0, w), random.randint(0, h)
        x2, y2 = random.randint(0, w), random.randint(0, h)
        draw.line([(x1, y1), (x2, y2)], fill=(220, 220, 220), width=1)

    # 文字——用大字号清晰字体
    font_size = 38
    font = None
    for path in [
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
    ]:
        try:
            font = ImageFont.truetype(path, font_size)
            break
        except (IOError, OSError):
            continue
    if font is None:
        font = ImageFont.load_default()

    x_offset = 14
    for ch in chars:
        y_offset = random.randint(5, 12)
        color = (random.randint(40, 100), random.randint(40, 100), random.randint(40, 100))
        draw.text((x_offset, y_offset), ch, fill=color, font=font)
        x_offset += random.randint(32, 36)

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
