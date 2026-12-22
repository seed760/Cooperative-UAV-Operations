# -*- coding: utf-8 -*-
"""配置加载：基础配置 + 实验覆盖配置，按层级深度合并。"""

import copy
from pathlib import Path

import yaml


def _merge(base, over):
    """递归合并：over 里的键覆盖 base，字典则逐层合并。"""
    out = copy.deepcopy(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_config(base_path, override_path=None):
    """读取 YAML 配置。override 只写需要改的字段即可。"""
    base = yaml.safe_load(Path(base_path).read_text(encoding="utf-8"))
    if not override_path:
        return base
    over = yaml.safe_load(Path(override_path).read_text(encoding="utf-8")) or {}
    return _merge(base, over)
