"""Markdown 技能解析与 zip 技能包处理。"""
import io
import re
import shutil
import zipfile
from pathlib import Path

FRONTMATTER_PATTERN = re.compile(r'^---\s*\n(.*?)\n---\s*\n?', re.S)
MAX_SKILL_NAME_LENGTH = 100
MAX_SKILL_DESCRIPTION_LENGTH = 500
MAX_SKILL_PACKAGE_ENTRIES = 200
MAX_SKILL_UNCOMPRESSED_SIZE = 10 * 1024 * 1024


class SkillValidationError(ValueError):
    """技能文件内容不合法"""


def _ensure_safe_member(name):
    if not name or name.startswith(('/', '\\')) or re.match(r'^[A-Za-z]:', name):
        raise SkillValidationError('技能包包含非法路径')
    parts = Path(name).parts
    if '..' in parts:
        raise SkillValidationError('技能包包含非法路径')


def _is_junk_member(name):
    parts = Path(name).parts
    return '__MACOSX' in parts or Path(name).name.startswith('._')


def _select_skill_markdown(markdown_infos):
    """任一层级的 SKILL.md 优先（取层级最浅者），否则唯一 .md，多个时拒绝。"""
    named = sorted(
        (info for info in markdown_infos if Path(info.filename).name.lower() == 'skill.md'),
        key=lambda info: (len(Path(info.filename).parts), info.filename),
    )
    if named:
        return named[0]
    if len(markdown_infos) == 1:
        return markdown_infos[0]
    names = '、'.join(Path(info.filename).as_posix() for info in markdown_infos[:5])
    raise SkillValidationError(
        f'技能包内有多个 Markdown 且未找到 SKILL.md：{names}，请提供 SKILL.md 指定技能说明'
    )


def read_skill_package(file_bytes):
    """
    在内存中校验 zip 技能包，返回 (markdown_text, member_names, markdown_name)。
    任一层级的 SKILL.md 优先；否则取唯一 .md；多个且无 SKILL.md 时拒绝。
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(file_bytes))
    except zipfile.BadZipFile:
        raise SkillValidationError('技能包不是有效的 zip 文件')

    infos = [info for info in archive.infolist() if not info.is_dir()]
    if not infos:
        raise SkillValidationError('技能包为空')
    if len(infos) > MAX_SKILL_PACKAGE_ENTRIES:
        raise SkillValidationError(f'技能包文件数不能超过 {MAX_SKILL_PACKAGE_ENTRIES} 个')
    if sum(info.file_size for info in infos) > MAX_SKILL_UNCOMPRESSED_SIZE:
        raise SkillValidationError('技能包解压后不能超过 10MB')
    for info in infos:
        _ensure_safe_member(info.filename)

    markdown_infos = [
        info for info in infos
        if info.filename.lower().endswith('.md') and not _is_junk_member(info.filename)
    ]
    if not markdown_infos:
        raise SkillValidationError('技能包内没有 Markdown 文件（建议提供 SKILL.md）')

    chosen = _select_skill_markdown(markdown_infos)

    try:
        text = archive.read(chosen).decode('utf-8-sig')
    except UnicodeDecodeError:
        raise SkillValidationError('技能 Markdown 需为 UTF-8 编码')

    return text, [info.filename for info in infos], chosen.filename


def extract_skill_package(file_bytes, target_dir):
    """安全解包到 target_dir，返回解出的文件数。"""
    archive = zipfile.ZipFile(io.BytesIO(file_bytes))
    target = Path(target_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)

    count = 0
    for info in archive.infolist():
        if info.is_dir() or _is_junk_member(info.filename):
            continue
        _ensure_safe_member(info.filename)
        dest = (target / info.filename).resolve()
        if target not in dest.parents:
            raise SkillValidationError('技能包包含非法路径')
        dest.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(info) as src, open(dest, 'wb') as out:
            shutil.copyfileobj(src, out)
        count += 1
    return count


def parse_skill_markdown(text, filename):
    text = (text or '').lstrip('\ufeff')
    name = Path(filename or '').stem.strip()[:MAX_SKILL_NAME_LENGTH]
    description = ''
    body = text

    match = FRONTMATTER_PATTERN.match(text)
    if match:
        meta = {}
        for line in match.group(1).splitlines():
            key, sep, value = line.partition(':')
            if sep:
                meta[key.strip().lower()] = value.strip()
        name = (meta.get('name') or name)[:MAX_SKILL_NAME_LENGTH]
        description = meta.get('description', '')[:MAX_SKILL_DESCRIPTION_LENGTH]
        body = text[match.end():]

    body = body.strip()
    if not name:
        raise SkillValidationError('技能名称不能为空，请在 frontmatter 中填写 name')
    if not body:
        raise SkillValidationError('技能正文为空，请在 frontmatter 之后填写提示词')

    return {'name': name, 'description': description, 'prompt_text': body}
