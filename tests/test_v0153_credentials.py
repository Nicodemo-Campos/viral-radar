from app.security.windows_credentials import (
    TARGET_YOUTUBE_API,
    USERNAME_YOUTUBE_API,
)


def test_windows_credential_identity_is_stable():
    assert TARGET_YOUTUBE_API == "ViralRadar:youtube_api_key"
    assert USERNAME_YOUTUBE_API == "youtube_api_key"


def test_windows_module_is_importable_cross_platform():
    assert isinstance(TARGET_YOUTUBE_API, str)
