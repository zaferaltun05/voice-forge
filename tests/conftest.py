import os

import pytest

from voiceforge.tts import list_windows_voices


@pytest.fixture(scope="session")
def windows_voices():
    voices = list_windows_voices()
    if not voices:
        pytest.skip("No Windows voices on this computer")
    return voices


os.environ["VOICEFORGE_QUIET"] = "1"
