# -*- coding: utf-8 -*-
"""pytest 配置：定义 --run-live 开关。

pytest_addoption 必须放在 conftest.py 里才会生效（放测试文件里没用）。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def pytest_addoption(parser):
    parser.addoption(
        '--run-live', action='store_true', default=False,
        help="跑联网测试（会真的调用 muscriptor 服务）",
    )


@pytest.fixture(scope='session')
def live_enabled(request):
    """联网测试的门槛：显式开启 + 服务在线。"""
    if not request.config.getoption('--run-live'):
        pytest.skip('联网测试，加 --run-live 才跑')

    from m2s_skill import transcribe as T
    if not T.check_server():
        pytest.skip('转谱服务当前不可用')
    return True
