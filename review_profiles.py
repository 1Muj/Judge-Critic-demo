"""Explicit, reproducible choices for the two supported review logics."""
PROFILES = {
    'v1': {'name': '直接看图', 'sharedVision': False},
    'v2': {'name': '共享视觉记录', 'sharedVision': True},
}


def logic_version(payload=None, settings=None):
    payload, settings = payload or {}, settings or {}
    value = payload.get('logicVersion', settings.get('logicVersion', 'v2'))
    if value not in PROFILES:
        raise ValueError('logicVersion只能是v1（直接看图）或v2（共享视觉记录）')
    return value


def skill_name(payload, settings=None):
    settings = settings or {}
    value = payload.get('criticSkill') or settings.get('criticSkill')
    if value not in (None, '', 'designer-ui-critic', 'designer-ui-critic-v2'):
        raise ValueError('criticSkill只能为designer-ui-critic、designer-ui-critic-v2或留空')
    return value or None
