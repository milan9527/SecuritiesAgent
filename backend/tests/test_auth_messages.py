"""登录提示测试 - 离线 (Cognito 打桩)"""
import boto3
import pytest

from api.auth import authenticate_cognito


class _Exceptions:
    class NotAuthorizedException(Exception):
        pass

    class UserNotFoundException(Exception):
        pass

    class InvalidPasswordException(Exception):
        pass


@pytest.mark.parametrize("exc", [_Exceptions.NotAuthorizedException, _Exceptions.UserNotFoundException])
def test_login_error_does_not_reveal_whether_user_exists(monkeypatch, exc):
    class Client:
        exceptions = _Exceptions

        def initiate_auth(self, **_):
            raise exc()

    monkeypatch.setattr(boto3, "client", lambda *a, **k: Client())
    assert authenticate_cognito("u", "p") == {"success": False, "error": "用户名或密码错误"}
