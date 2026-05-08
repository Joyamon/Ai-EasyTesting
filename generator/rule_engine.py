"""
规则引擎模块
基于正则/关键词 + pytest 风格模板，对需求文本进行结构化解析，
生成基础测试用例（边界值、必填项、格式校验等），不依赖 LLM。
"""
import re
from typing import List, Dict


# ─────────────────────────────────────────────
# 测试用例模板库（pytest given/when/then 风格）
# ─────────────────────────────────────────────
FIELD_TEMPLATES = {
    "手机号": [
        {
            "title": "手机号格式校验 - 有效手机号",
            "preconditions": "打开注册/登录页面，网络正常",
            "steps": ["在手机号输入框中输入有效手机号 '13800138000'", "点击提交按钮", "等待系统响应"],
            "expected_result": "操作成功，页面跳转或显示成功提示",
            "priority": "High",
            "category": "格式校验",
        },
        {
            "title": "手机号格式校验 - 非法格式（5位数字）",
            "preconditions": "打开注册/登录页面",
            "steps": ["在手机号输入框中输入 '12345'", "点击提交按钮"],
            "expected_result": "提示'手机号格式错误'，表单不提交",
            "priority": "High",
            "category": "格式校验",
        },
        {
            "title": "手机号格式校验 - 非数字字符",
            "preconditions": "打开注册/登录页面",
            "steps": ["在手机号输入框中输入 'abc12345678'", "点击提交按钮"],
            "expected_result": "提示'手机号格式错误'，表单不提交",
            "priority": "Medium",
            "category": "格式校验",
        },
        {
            "title": "手机号格式校验 - 空值",
            "preconditions": "打开注册/登录页面",
            "steps": ["手机号输入框保持为空", "点击提交按钮"],
            "expected_result": "提示'手机号不能为空'，表单不提交",
            "priority": "High",
            "category": "格式校验",
        },
    ],
    "邮箱": [
        {
            "title": "邮箱格式校验 - 有效邮箱",
            "preconditions": "打开相关页面",
            "steps": ["输入有效邮箱 'test@example.com'", "点击提交"],
            "expected_result": "操作成功",
            "priority": "High",
            "category": "格式校验",
        },
        {
            "title": "邮箱格式校验 - 缺少@符号",
            "preconditions": "打开相关页面",
            "steps": ["输入邮箱 'testexample.com'（缺少@）", "点击提交"],
            "expected_result": "提示'邮箱格式错误'",
            "priority": "High",
            "category": "格式校验",
        },
        {
            "title": "邮箱格式校验 - 空值",
            "preconditions": "打开相关页面",
            "steps": ["邮箱输入框保持为空", "点击提交"],
            "expected_result": "提示'邮箱不能为空'",
            "priority": "High",
            "category": "格式校验",
        },
    ],
    "密码": [
        {
            "title": "密码强度校验 - 弱密码（纯数字6位）",
            "preconditions": "打开注册页面",
            "steps": ["输入密码 '123456'", "点击提交"],
            "expected_result": "提示密码强度不足",
            "priority": "High",
            "category": "格式校验",
        },
        {
            "title": "密码强度校验 - 强密码",
            "preconditions": "打开注册页面",
            "steps": ["输入密码 'Test@1234'", "点击提交"],
            "expected_result": "密码校验通过",
            "priority": "High",
            "category": "格式校验",
        },
        {
            "title": "密码长度校验 - 少于最小长度",
            "preconditions": "打开注册页面",
            "steps": ["输入密码 '123'（低于最小长度）", "点击提交"],
            "expected_result": "提示密码长度不足",
            "priority": "High",
            "category": "边界值",
        },
    ],
    "登录": [
        {
            "title": "登录功能 - 正确用户名密码",
            "preconditions": "系统已有注册用户，进入登录页",
            "steps": ["输入正确用户名", "输入正确密码", "点击登录按钮"],
            "expected_result": "登录成功，跳转到首页/个人中心",
            "priority": "High",
            "category": "功能测试",
        },
        {
            "title": "登录功能 - 错误密码",
            "preconditions": "进入登录页",
            "steps": ["输入正确用户名", "输入错误密码", "点击登录按钮"],
            "expected_result": "提示'用户名或密码错误'，停留在登录页",
            "priority": "High",
            "category": "异常测试",
        },
        {
            "title": "登录功能 - 用户名或密码为空",
            "preconditions": "进入登录页",
            "steps": ["不填用户名/密码", "直接点击登录按钮"],
            "expected_result": "提示必填项不能为空",
            "priority": "High",
            "category": "格式校验",
        },
        {
            "title": "登录功能 - 连续多次失败后锁定",
            "preconditions": "进入登录页",
            "steps": ["输入错误密码连续5次", "再次尝试登录"],
            "expected_result": "账号被临时锁定，提示稍后再试或发送验证码",
            "priority": "Medium",
            "category": "异常测试",
        },
    ],
    "注册": [
        {
            "title": "注册功能 - 正常注册新用户",
            "preconditions": "打开注册页面，该用户名尚未注册",
            "steps": ["填写合法用户名", "填写合法密码并确认", "填写有效邮箱/手机", "点击注册按钮"],
            "expected_result": "注册成功，自动跳转到登录页或首页",
            "priority": "High",
            "category": "功能测试",
        },
        {
            "title": "注册功能 - 重复用户名",
            "preconditions": "系统中已存在该用户名",
            "steps": ["输入已存在的用户名", "填写其他信息", "点击注册"],
            "expected_result": "提示'该用户名已存在'",
            "priority": "High",
            "category": "异常测试",
        },
        {
            "title": "注册功能 - 两次密码不一致",
            "preconditions": "打开注册页面",
            "steps": ["输入密码", "输入不同的确认密码", "点击注册"],
            "expected_result": "提示'两次密码输入不一致'",
            "priority": "High",
            "category": "格式校验",
        },
    ],
    "搜索": [
        {
            "title": "搜索功能 - 关键词搜索",
            "preconditions": "已进入搜索页面",
            "steps": ["输入有效关键词", "点击搜索按钮"],
            "expected_result": "返回与关键词相关的结果列表",
            "priority": "High",
            "category": "功能测试",
        },
        {
            "title": "搜索功能 - 空关键词搜索",
            "preconditions": "进入搜索页面",
            "steps": ["不输入任何关键词", "点击搜索"],
            "expected_result": "提示'请输入搜索关键词'或返回空结果",
            "priority": "Medium",
            "category": "边界值",
        },
        {
            "title": "搜索功能 - 特殊字符搜索",
            "preconditions": "进入搜索页面",
            "steps": ["输入特殊字符 '<script>alert(1)</script>'", "点击搜索"],
            "expected_result": "特殊字符被转义处理，不触发 XSS，返回无结果或提示",
            "priority": "High",
            "category": "异常测试",
        },
    ],
    "上传": [
        {
            "title": "文件上传 - 正常上传",
            "preconditions": "进入上传页面",
            "steps": ["选择符合要求的文件", "点击上传按钮"],
            "expected_result": "文件上传成功，显示成功提示",
            "priority": "High",
            "category": "功能测试",
        },
        {
            "title": "文件上传 - 超出大小限制",
            "preconditions": "进入上传页面",
            "steps": ["选择超出大小限制的文件", "点击上传"],
            "expected_result": "提示'文件大小超出限制'，上传被阻止",
            "priority": "High",
            "category": "边界值",
        },
        {
            "title": "文件上传 - 不支持的文件类型",
            "preconditions": "进入上传页面",
            "steps": ["选择不支持类型的文件（如 .exe）", "点击上传"],
            "expected_result": "提示'不支持该文件格式'",
            "priority": "High",
            "category": "异常测试",
        },
    ],
    "权限": [
        {
            "title": "权限校验 - 未登录访问受保护页面",
            "preconditions": "用户未登录",
            "steps": ["直接访问需登录才能访问的页面URL"],
            "expected_result": "重定向到登录页，提示'请先登录'",
            "priority": "High",
            "category": "权限测试",
        },
        {
            "title": "权限校验 - 普通用户访问管理员页面",
            "preconditions": "已以普通用户身份登录",
            "steps": ["访问管理员专属页面URL"],
            "expected_result": "返回403或重定向，提示权限不足",
            "priority": "High",
            "category": "权限测试",
        },
    ],
    "删除": [
        {
            "title": "删除功能 - 正常删除",
            "preconditions": "列表中已有数据",
            "steps": ["点击目标数据的删除按钮", "确认删除弹窗"],
            "expected_result": "数据被删除，列表刷新，显示成功提示",
            "priority": "High",
            "category": "功能测试",
        },
        {
            "title": "删除功能 - 取消删除",
            "preconditions": "列表中已有数据",
            "steps": ["点击删除按钮", "弹窗中点击'取消'"],
            "expected_result": "数据未被删除，列表保持不变",
            "priority": "Medium",
            "category": "功能测试",
        },
    ],
    "分页": [
        {
            "title": "分页功能 - 翻页测试",
            "preconditions": "列表数据量超过一页",
            "steps": ["点击下一页按钮", "点击指定页码"],
            "expected_result": "正确显示对应页码数据",
            "priority": "Medium",
            "category": "功能测试",
        },
        {
            "title": "分页功能 - 边界页（第一页/最后一页）",
            "preconditions": "列表有多页数据",
            "steps": ["停留在第一页时点击上一页", "停留在最后一页时点击下一页"],
            "expected_result": "第一页的上一页按钮置灰或不可点击；最后一页的下一页同理",
            "priority": "Medium",
            "category": "边界值",
        },
    ],
    "支付": [
        {
            "title": "支付功能 - 正常支付流程",
            "preconditions": "用户已登录，有待支付订单",
            "steps": ["选择支付方式", "确认订单金额", "完成支付"],
            "expected_result": "支付成功，订单状态更新为已支付",
            "priority": "High",
            "category": "功能测试",
        },
        {
            "title": "支付功能 - 余额不足",
            "preconditions": "用户账户余额不足",
            "steps": ["选择余额支付", "点击确认支付"],
            "expected_result": "提示'余额不足'，支付失败",
            "priority": "High",
            "category": "异常测试",
        },
    ],
}

# 数字字段边界值：识别 "字段 取值范围 min~max" 模式
NUMBER_RANGE_PATTERN = re.compile(
    r'([^\s，。,]{1,10})\s*(?:取值范围|介于|范围|限制|在)\s*(\d+)\s*[-~～至到]\s*(\d+)'
)

# 通用必填字段识别
REQUIRED_FIELD_PATTERN = re.compile(r'([^\s，。,]{1,15})(?:为必填|必须填写|不能为空|不可为空|required)')


def _boundary_cases(field: str, min_val: int, max_val: int) -> List[Dict]:
    """为数值字段生成4个边界值用例（最小、最小-1、最大、最大+1）"""
    tests = [
        (min_val,     '操作成功', 'High',   '正常值'),
        (min_val - 1, '提示超出范围或不合法', 'High', '下边界-1'),
        (max_val,     '操作成功', 'High',   '正常值'),
        (max_val + 1, '提示超出范围或不合法', 'High', '上边界+1'),
    ]
    cases = []
    for val, expected, priority, desc in tests:
        cases.append({
            'title': f'{field} 边界值测试 - {desc}（{val}）',
            'preconditions': f'进入包含{field}字段的页面',
            'steps': [f'在 {field} 输入框中输入 {val}', '点击提交/保存'],
            'expected_result': expected,
            'priority': priority,
            'category': '边界值',
        })
    return cases


def _required_field_cases(field: str) -> List[Dict]:
    """为必填字段生成空值用例"""
    return [{
        'title': f'{field} 必填校验 - 提交空值',
        'preconditions': '进入相关页面',
        'steps': [f'将 {field} 输入框清空', '点击提交/保存'],
        'expected_result': f'提示"{field}不能为空"，表单不提交',
        'priority': 'High',
        'category': '格式校验',
    }]


def parse_requirement_by_rules(raw_text: str) -> List[Dict]:
    """
    基于关键词和正则提取字段，生成测试用例。
    返回符合 TestCase 模型的 dict 列表。
    """
    generated: List[Dict] = []
    seen_titles: set = set()

    def add_cases(cases: List[Dict]):
        for c in cases:
            if c['title'] not in seen_titles:
                seen_titles.add(c['title'])
                generated.append(c)

    # 1. 关键词匹配 → 字段模板
    keyword_map = {
        r'手机|手机号|mobile|phone': '手机号',
        r'邮箱|email|e-mail': '邮箱',
        r'密码|password|口令': '密码',
        r'登录|登陆|login|sign in': '登录',
        r'注册|register|sign up': '注册',
        r'搜索|查询|search': '搜索',
        r'上传|upload|附件|文件': '上传',
        r'权限|授权|鉴权|role|permission': '权限',
        r'删除|delete|移除|remove': '删除',
        r'分页|翻页|pagination|page': '分页',
        r'支付|付款|payment|购买|下单': '支付',
    }
    for pattern, key in keyword_map.items():
        if re.search(pattern, raw_text, re.I) and key in FIELD_TEMPLATES:
            add_cases(FIELD_TEMPLATES[key])

    # 2. 数字范围边界值
    for match in NUMBER_RANGE_PATTERN.finditer(raw_text):
        field, min_str, max_str = match.groups()
        add_cases(_boundary_cases(field, int(min_str), int(max_str)))

    # 3. 必填字段校验
    for match in REQUIRED_FIELD_PATTERN.finditer(raw_text):
        field = match.group(1).strip()
        add_cases(_required_field_cases(field))

    # 4. 通用兜底：如果以上规则没有命中任何内容，生成一个基础功能验证用例
    if not generated:
        generated.append({
            'title': '基础功能验证',
            'preconditions': '系统正常运行',
            'steps': ['按照需求描述执行基本操作流程'],
            'expected_result': '功能符合需求描述，无报错',
            'priority': 'Medium',
            'category': '功能测试',
        })

    return generated


def extract_features(raw_text: str) -> Dict:
    """
    从需求文本中提取功能特征摘要，用于存储到 Requirement.extracted_features。
    """
    features = {
        'keywords_found': [],
        'number_ranges': [],
        'required_fields': [],
    }
    keyword_map = {
        r'手机|手机号': '手机号',
        r'邮箱|email': '邮箱',
        r'密码': '密码',
        r'登录': '登录',
        r'注册': '注册',
        r'搜索|查询': '搜索',
        r'上传': '文件上传',
        r'权限': '权限控制',
        r'删除': '删除操作',
        r'分页': '分页功能',
        r'支付': '支付流程',
    }
    for pattern, label in keyword_map.items():
        if re.search(pattern, raw_text, re.I):
            features['keywords_found'].append(label)

    for match in NUMBER_RANGE_PATTERN.finditer(raw_text):
        field, min_str, max_str = match.groups()
        features['number_ranges'].append({'field': field, 'min': int(min_str), 'max': int(max_str)})

    for match in REQUIRED_FIELD_PATTERN.finditer(raw_text):
        features['required_fields'].append(match.group(1).strip())

    return features
