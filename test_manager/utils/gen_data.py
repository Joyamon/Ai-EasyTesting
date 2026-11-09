from faker import Faker
import random
import re
from typing import List
import json

fake = Faker("zh_CN")

_IDENTIFIER_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_MAX_ROWS = 10000


def _validate_identifier(name, label='标识符'):
    if not isinstance(name, str) or not _IDENTIFIER_RE.match(name):
        raise ValueError(f'{label} "{name}" 不是合法的 SQL 标识符')
    return name


def _validate_fields(fields):
    for field in fields:
        name = field.get('name')
        _validate_identifier(name, '字段名')

        field_type = field.get('type')
        if field_type == 'enum' and not field.get('values'):
            raise ValueError(f'枚举字段 "{name}" 缺少候选值')
        if field_type in ('integer', 'float'):
            low = field.get('min', 0)
            high = field.get('max', 100)
            if low > high:
                raise ValueError(f'字段 "{name}" 的 min 不能大于 max')

"""
为每个字段设计生成规则
string：随机英文字母、数字组合，可根据 length 指定长度
integer：在 min/max 范围内随机生成
float：指定精度随机生成
email：生成格式化邮箱，如 nameXXXX@test.com
datetime/date：随机生成日期时间
enum/bool：随机选择或取 true/false
...
"""

# 字段定义
fields = [
    {"name": "age", "type": "integer", "min": 18, "max": 60, "required": False},
    {"name": "email", "type": "string", "format": "email", "required": True},
    {"name": "address", "type": "address", "required": False},
    {"name": "phone", "type": "phone", "required": False},
    {"name": "url", "type": "url", "required": False},
    {"name": "city", "type": "city", "required": False},
    {"name": "job", "type": "job", "required": False},
    {"name": "company", "type": "company", "required": False},
    {"name": "username", "type": "username", "required": False},

]


def gen_field(field):
    if field["type"] == "string":
        if field.get("format") == "email":
            return fake.email()
        length = field.get("length", 8)
        return fake.pystr(min_chars=length, max_chars=length)
    elif field["type"] == "integer":
        return random.randint(field.get("min", 0), field.get("max", 100))
    elif field["type"] == "datetime":
        return fake.date_time().isoformat()
    elif field["type"] == "float":
        return round(random.uniform(field.get("min", 0), field.get("max", 100)), field.get("precision", 2))
    elif field["type"] == "bool":
        return random.choice([True, False])
    elif field["type"] == "enum":
        return random.choice(field.get("values", []))
    elif field["type"] == "address":
        return fake.address()
    elif field["type"] == "phone":
        return fake.phone_number()
    elif field["type"] == "url":
        return fake.url()
    elif field["type"] == "city":
        return fake.city()
    elif field["type"] == "job":
        return fake.job()
    elif field["type"] == "company":
        return fake.company()
    elif field["type"] == "website":
        return fake.url()
    elif field["type"] == "username":
        return fake.name()
    else:
        return None


def gen_row(fields):
    return {f["name"]: gen_field(f) for f in fields}


def auto_gen_data(fields: List, num: int = 1):
    _validate_fields(fields)
    num = int(num)
    if num < 0 or num > _MAX_ROWS:
        raise ValueError(f'生成条数必须在 0-{_MAX_ROWS} 之间')

    # 生成num条测试数据
    test_data = [gen_row(fields) for _ in range(num)]
    res = json.dumps(test_data, indent=4, ensure_ascii=False)
    return res


def generate_sql(fields: List, num: int = 1, table_name: str = "test_data") -> str:
    """
    生成 INSERT SQL 语句
    :param fields: 字段配置列表
    :param num: 生成条数
    :param table_name: 表名
    :return: SQL 语句字符串
    """
    if not fields:
        return ""

    _validate_identifier(table_name, '表名')
    _validate_fields(fields)
    num = int(num)
    if num < 0 or num > _MAX_ROWS:
        raise ValueError(f'生成条数必须在 0-{_MAX_ROWS} 之间')

    data = [gen_row(fields) for _ in range(num)]
    columns = [f["name"] for f in fields]

    # 构建 VALUES 部分
    value_parts = []
    for row in data:
        values = []
        for col in columns:
            val = row.get(col)
            if val is None:
                values.append("NULL")
            elif isinstance(val, bool):
                values.append("1" if val else "0")
            elif isinstance(val, (int, float)):
                values.append(str(val))
            elif isinstance(val, str):
                # 转义单引号
                escaped = val.replace("'", "''")
                values.append(f"'{escaped}'")
            else:
                escaped = str(val).replace("'", "''")
                values.append(f"'{escaped}'")
        value_parts.append(f"({', '.join(values)})")

    columns_str = ", ".join(columns)
    values_str = ",\n".join(value_parts)

    sql = f"INSERT INTO {table_name} ({columns_str}) VALUES\n{values_str};"
    return sql


if __name__ == '__main__':
    print(auto_gen_data(fields, 10))
