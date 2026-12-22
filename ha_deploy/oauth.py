"""Short-lived Yandex authorization sessions. Credentials never enter the journal."""
import base64
import hashlib
import json
import re
import secrets
import threading
import time
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

SCOPE = 'cloud_api:disk.app_folder'
REDIRECT = 'https://oauth.yandex.ru/verification_code'


class OAuthError(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def exchange(fields):
    request = Request('https://oauth.yandex.ru/token',
                      data=urlencode(fields).encode(), method='POST',
                      headers={'Content-Type':'application/x-www-form-urlencoded'})
    try:
        with build_opener(NoRedirect).open(request, timeout=25) as response:
            data = response.read(65537)
            if len(data)>65536:
                raise OAuthError('auth')
            return json.loads(data)
    except HTTPError as exc:
        exc.close()
        raise OAuthError('network' if exc.code in (429,500,502,503,504) else 'auth') from None
    except (URLError, TimeoutError, OSError):
        raise OAuthError('network') from None
    except (ValueError, UnicodeError):
        raise OAuthError('auth') from None


class Sessions:
    def __init__(self):
        self.lock=threading.Lock()
        self.pending={}

    def start(self, client_id, client_secret):
        if (not isinstance(client_id,str) or not re.fullmatch(r'[a-fA-F0-9]{32}',client_id)
                or not isinstance(client_secret,str)
                or not re.fullmatch(r'[A-Za-z0-9_-]{16,256}',client_secret)):
            raise OAuthError('invalid')
        verifier=secrets.token_urlsafe(48)
        ident=secrets.token_urlsafe(32)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        with self.lock:
            self.pending={k:v for k,v in self.pending.items() if v[0]>time.monotonic()}
            if len(self.pending)>=4:
                raise OAuthError('busy')
            self.pending[ident]=(time.monotonic()+300,client_id,client_secret,verifier)
        url='https://oauth.yandex.ru/authorize?'+urlencode(dict(response_type='code',
            client_id=client_id,redirect_uri=REDIRECT,scope=SCOPE,force_confirm='yes',
            state=ident,code_challenge=challenge,code_challenge_method='S256'))
        return dict(session=ident,url=url,expires_in=300)

    def finish(self, ident, code):
        with self.lock:
            session=self.pending.pop(ident,None) if isinstance(ident,str) else None
        if not session or session[0]<=time.monotonic():
            raise OAuthError('auth')
        if not isinstance(code,str) or not re.fullmatch(r'[A-Za-z0-9_-]{6,128}',code):
            raise OAuthError('invalid')
        _,client_id,client_secret,verifier=session
        token=exchange(dict(grant_type='authorization_code',code=code,client_id=client_id,
                            client_secret=client_secret,redirect_uri=REDIRECT,code_verifier=verifier))
        return client_id,client_secret,token

    def clear(self):
        with self.lock:
            self.pending.clear()
