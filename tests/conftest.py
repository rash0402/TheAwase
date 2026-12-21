import pytest

from theawase.core.params import CoreParams


@pytest.fixture
def params() -> CoreParams:
    return CoreParams()
