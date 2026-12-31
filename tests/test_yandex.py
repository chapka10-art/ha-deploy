from contextlib import closing
import configparser
import json
import secrets
import sqlite3
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from urllib.error import HTTPError, URLError

import oauth
from storage import Store, DriveError


class YandexTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=Store(self.temp.name)
        self.client=secrets.token_hex(16)
        self.secret=secrets.token_hex(24)
        self.token=dict(access_token=secrets.token_urlsafe(24),refresh_token=secrets.token_urlsafe(24),expires_in=3600)

    def profile(self):
        with patch.object(self.store,'run'):
            self.store.connect(self.token,self.client,self.secret)

    def test_oauth_pkce_one_use(self):
        session=self.store.oauth.start(self.client,self.secret)
        query=parse_qs(urlsplit(session['url']).query)
        self.assertEqual(query['scope'],[oauth.SCOPE])
        self.assertEqual(query['code_challenge_method'],['S256'])
        self.assertNotIn(self.secret,str(session))
        with patch('oauth.exchange',return_value=self.token) as request:
            result=self.store.oauth.finish(session['session'],secrets.token_hex(5))
        self.assertEqual(result,(self.client,self.secret,self.token))
        verifier=request.call_args.args[0]['code_verifier']
        import base64,hashlib
        self.assertEqual(base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('='),query['code_challenge'][0])
        with self.assertRaises(oauth.OAuthError):
            self.store.oauth.finish(session['session'],'123456')

    def test_invalid_and_expired_sessions(self):
        for client,secret in [('',self.secret),(self.client,'x'),('x\n',self.secret)]:
            with self.assertRaises(oauth.OAuthError):
                self.store.oauth.start(client,secret)
        session=self.store.oauth.start(self.client,self.secret)
        with patch('oauth.time.monotonic',return_value=time.monotonic()+301),patch('oauth.exchange') as request:
            with self.assertRaises(oauth.OAuthError):
                self.store.oauth.finish(session['session'],'123456')
            request.assert_not_called()

    def test_atomic_profile_and_minimal_scope(self):
        self.profile()
        previous=self.store.config.read_bytes()
        with patch.object(self.store,'run',side_effect=DriveError('denied')):
            with self.assertRaises(DriveError):
                self.store.connect(self.token,self.client,self.secret)
        self.assertEqual(previous,self.store.config.read_bytes())
        self.assertFalse((self.store.path/'pending.conf').exists())
        text=previous.decode()
        self.assertIn('app_folder = true',text)
        self.assertIn('type = yandex',text)
        self.assertNotIn('root_folder_id',text)
        with patch('storage.subprocess.run') as run:
            self.store.execute('init',None)
        self.assertNotIn(self.secret,str(run.call_args))
        self.assertNotIn(self.token['access_token'],str(run.call_args))

    def test_api_authorization_and_no_secret_responses(self):
        import http.client
        import threading
        from server import Server
        with Server(('127.0.0.1',0),self.store,local=True) as server:
            worker=threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                def post(action,params):
                    conn=http.client.HTTPConnection('127.0.0.1',server.server_port)
                    conn.request('POST','/service/'+action,json.dumps(params),{'X-HA-Deploy':'1','Origin':'https://ha.test'})
                    response=conn.getresponse();data=response.read();conn.close()
                    return response.status,json.loads(data)
                status,session=post('authorize',dict(client_id=self.client,client_secret=self.secret))
                self.assertEqual(status,200)
                self.assertNotIn(self.secret,str(session))
                with patch('oauth.exchange',return_value=self.token),patch.object(self.store,'run'):
                    status,task=post('connect',dict(session=session['session'],code='123456'))
                    self.assertEqual(status,202)
                    for _ in range(100):
                        status,result=post('poll',task)
                        if status!=202:break
                        time.sleep(.01)
                    self.assertEqual(status,200)
                status,state=post('state',{})
                self.assertTrue(state['connected'])
                public=json.dumps([state,self.store.records({}),result])
                for value in (self.secret,self.token['access_token'],self.token['refresh_token']):
                    self.assertNotIn(value,public)
                status,task=post('disconnect',{})
                for _ in range(100):
                    status,result=post('poll',task)
                    if status!=202:break
                    time.sleep(.01)
                self.assertEqual(status,200)
                self.assertFalse(self.store.config.exists())
            finally:
                server.shutdown()
                worker.join()

    def test_refresh_survives_restart(self):
        self.profile()
        parser=configparser.ConfigParser();parser.read(self.store.config)
        token=json.loads(parser['deploy']['token'])
        token['expiry']=(datetime.now(timezone.utc)-timedelta(seconds=5)).isoformat()
        parser['deploy']['token']=json.dumps(token)
        with self.store.config.open('w') as stream:parser.write(stream)
        fresh=dict(access_token=secrets.token_urlsafe(24),refresh_token=secrets.token_urlsafe(24),expires_in=3600)
        with patch('oauth.exchange',return_value=fresh) as request:
            self.store.refresh(self.store.config)
            again=Store(self.store.path)
            again.refresh(again.config)
            request.assert_called_once()
        self.assertIn(fresh['access_token'],again.config.read_text())
        self.assertIn(fresh['refresh_token'],again.config.read_text())
        self.assertEqual(again.records({}),[])

    def test_refresh_failure_retains_profile(self):
        self.profile()
        text=self.store.config.read_text()
        parser=configparser.ConfigParser();parser.read_string(text)
        token=json.loads(parser['deploy']['token']);token['expiry']='2000-01-01T00:00:00+00:00'
        parser['deploy']['token']=json.dumps(token)
        with self.store.config.open('w') as stream:parser.write(stream)
        previous=self.store.config.read_bytes()
        for reason in ('auth','network'):
            with patch('oauth.exchange',side_effect=oauth.OAuthError(reason)):
                with self.assertRaisesRegex(DriveError,reason):self.store.refresh(self.store.config)
            self.assertEqual(previous,self.store.config.read_bytes())

    def test_network_status_redaction(self):
        self.profile()
        for message,reason in [(b'401','auth'),(b'403','denied'),(b'429','network'),(b'503','network')]:
            with patch('storage.subprocess.run',side_effect=subprocess.CalledProcessError(1,[],stderr=message+self.secret.encode())):
                with self.assertRaisesRegex(DriveError,'^'+reason+'$'):self.store.run('lsjson','deploy:HA-Deploy')
        with patch('storage.subprocess.run',side_effect=subprocess.TimeoutExpired([],1)):
            with self.assertRaisesRegex(DriveError,'network'):self.store.run('lsjson','deploy:HA-Deploy')

    def test_oauth_network_status(self):
        for status,reason in [(400,'auth'),(401,'auth'),(403,'auth'),(429,'network'),(503,'network')]:
            with patch('oauth.build_opener') as opener:
                opener.return_value.open.side_effect=HTTPError('https://oauth.yandex.ru/token',status,'',{},None)
                with self.assertRaisesRegex(oauth.OAuthError,reason):oauth.exchange({})
        with patch('oauth.build_opener') as opener:
            opener.return_value.open.side_effect=URLError('network')
            with self.assertRaisesRegex(oauth.OAuthError,'network'):oauth.exchange({})

    def test_migration_preserves_local_data(self):
        old=self.store.path/'drive.conf';old.write_text(self.secret)
        self.store.log('backup',True,report='saved')
        self.store.overview('catalog',[{'name':'old.zip'}])
        names=self.store.folders();names['reports']='Reports';self.store.folders(names)
        with closing(sqlite3.connect(self.store.db)) as db,db:db.execute("DELETE FROM migrations")
        again=Store(self.store.path)
        self.assertFalse(old.exists())
        self.assertFalse(again.config.exists())
        self.assertEqual((again.path/'legacy-google/drive.conf').read_text(),self.secret)
        self.assertEqual(again.folders(),names)
        self.assertEqual(len(again.records({})),1)
        self.assertIsNone(again.overview('catalog'))
        with closing(sqlite3.connect(again.db)) as db:self.assertEqual(db.execute('SELECT body FROM reports').fetchone()[0],'saved')
        Store(again.path)

    def test_no_traversal_or_wrong_role(self):
        with patch.object(self.store,'run') as run:
            for name in ('../escape','/root','a/b','a\\b','a:b'):
                with self.assertRaises(ValueError):self.store.read_known('packages',dict(name=name,size=0))
            for role in ('packages','reports'):
                with self.assertRaises(ValueError):self.store.execute('zip',role,data=b'PK')
            run.assert_not_called()
