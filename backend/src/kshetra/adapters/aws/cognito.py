"""Login through Amazon Cognito. This application never sees anyone's password."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

import boto3
import httpx
import jwt

from kshetra.domain.errors import NameTaken, NotLoggedIn
from kshetra.domain.types import LoginResult, LoginState


class CognitoLogin:
    def __init__(
        self,
        *,
        pool_id: str,
        client_id: str,
        client_secret: str,
        domain: str,
        base_url: str,
        region: str,
    ) -> None:
        self._idp: Any = boto3.client("cognito-idp", region_name=region)
        self._pool_id = pool_id
        self._client_id = client_id
        self._client_secret = client_secret
        self._domain = domain.rstrip("/")
        self._base_url = base_url
        self._callback = f"{base_url}/api/v1/auth/callback"
        self._issuer = f"https://cognito-idp.{region}.amazonaws.com/{pool_id}"
        self._keys = jwt.PyJWKClient(f"{self._issuer}/.well-known/jwks.json", timeout=5)

    def login_url(self, state: str, nonce: str, challenge: str) -> str:
        query = {
            "response_type": "code",
            "client_id": self._client_id,
            "redirect_uri": self._callback,
            "scope": "openid",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        return f"{self._domain}/oauth2/authorize?{urlencode(query)}"

    def exchange(self, code: str, state: LoginState) -> LoginResult:
        reply = httpx.post(
            f"{self._domain}/oauth2/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self._callback,
                "code_verifier": state.verifier,
            },
            auth=(self._client_id, self._client_secret),
            timeout=8,
        )
        if reply.status_code != 200:
            raise NotLoggedIn
        return self.read_token(reply.json()["id_token"], state.nonce)

    def read_token(self, token: str, nonce: str) -> LoginResult:
        """Checks signature, issuer, audience, expiry, kind and nonce."""
        try:
            claims = jwt.decode(
                token,
                self._keys.get_signing_key_from_jwt(token).key,
                algorithms=["RS256"],
                audience=self._client_id,
                issuer=self._issuer,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
        except jwt.PyJWTError as error:
            raise NotLoggedIn from error
        if claims.get("token_use") != "id" or claims.get("nonce") != nonce:
            raise NotLoggedIn
        return LoginResult(claims["sub"], claims["cognito:username"])

    def logout_url(self) -> str:
        query = urlencode({"client_id": self._client_id, "logout_uri": self._base_url})
        return f"{self._domain}/logout?{query}"

    def create(self, username: str, password: str) -> str:
        """Makes a login that must choose its own password the first time."""
        try:
            reply = self._idp.admin_create_user(
                UserPoolId=self._pool_id,
                Username=username,
                TemporaryPassword=password,
                MessageAction="SUPPRESS",
            )
        except self._idp.exceptions.UsernameExistsException as error:
            raise NameTaken from error
        return next(str(a["Value"]) for a in reply["User"]["Attributes"] if a["Name"] == "sub")

    def reset(self, login_id: str, password: str) -> None:
        self._idp.admin_set_user_password(
            UserPoolId=self._pool_id, Username=login_id, Password=password, Permanent=False
        )
        self._idp.admin_user_global_sign_out(UserPoolId=self._pool_id, Username=login_id)

    def disable(self, login_id: str) -> None:
        self._idp.admin_disable_user(UserPoolId=self._pool_id, Username=login_id)
        self._idp.admin_user_global_sign_out(UserPoolId=self._pool_id, Username=login_id)

    def delete(self, login_id: str) -> None:
        self._idp.admin_delete_user(UserPoolId=self._pool_id, Username=login_id)
