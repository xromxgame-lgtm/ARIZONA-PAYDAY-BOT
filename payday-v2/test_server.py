import hashlib
import hmac
import json
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlencode
from concurrent.futures import ThreadPoolExecutor
import server
from fastapi import HTTPException
from fastapi.testclient import TestClient
from unittest.mock import patch

class BackendTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        server.DB=str(Path(self.temp.name)/"data.sqlite3")
        server.init_db()
    def tearDown(self): self.temp.cleanup()
    def sign(self, user=123, age=0):
        token="test-token"
        fields={"user":json.dumps({"id":user}),"auth_date":str(int(time.time())-age)}
        check="\n".join(f"{k}={v}" for k,v in sorted(fields.items()))
        key=hmac.new(b"WebAppData",token.encode(),hashlib.sha256).digest()
        fields["hash"]=hmac.new(key,check.encode(),hashlib.sha256).hexdigest()
        return urlencode(fields)
    def test_auth(self):
        value=self.sign()
        self.assertEqual(server.validate_init_data(value,"test-token")["id"],123)
        for invalid in [value+"0",self.sign(age=90000),value+"&auth_date=1"]:
            with self.assertRaises(HTTPException):
                server.validate_init_data(invalid,"test-token")
    def test_spin_concurrency(self):
        def spin(_):
            try:
                with server.db(True) as conn: return server.award(conn,123,1000000)
            except HTTPException as e: return e.status_code
        with ThreadPoolExecutor(4) as pool: results=list(pool.map(spin,range(4)))
        self.assertEqual(sum(isinstance(x,dict) for x in results),1)
        self.assertEqual(results.count(429),3)
        with server.db(True) as conn:
            state=server.data(conn,123)
            self.assertEqual(len(state["history"]),1)
            self.assertIn(state["balance"],server.PRIZES)
            server.award(conn,123,1000000+server.COOLDOWN_MS)
            self.assertEqual(len(server.data(conn,123)["history"]),2)
    def test_http_api(self):
        with patch.object(server,"TOKEN","test-token"), patch.object(server,"ADMIN_IDS",{555}), patch.object(server,"INGEST_KEY","test-key"), patch.object(server,"send_message",return_value=True), TestClient(server.app) as client:
            self.assertEqual(client.get("/health").status_code,200)
            self.assertEqual(client.get("/api/state").status_code,401)
            headers={"X-Telegram-Init-Data":self.sign()}
            self.assertEqual(client.get("/api/state",headers=headers).status_code,200)
            self.assertEqual(client.put("/api/profile",headers=headers,json={"nick":"Test_User","uid":"123","server":32,"filters":{"payday":True}}).status_code,200)
            self.assertEqual(client.post("/api/spin",headers=headers).status_code,200)
            self.assertEqual(client.post("/api/spin",headers=headers).status_code,429)
            event={"source_id":"verified-one","server":32,"category":"payday","message":"Test"}
            self.assertEqual(client.post("/api/admin/events",headers=headers,json=event).status_code,403)
            self.assertEqual(client.post("/api/ingest",json=event).status_code,403)
            out=client.post("/api/ingest",headers={"X-Ingest-Key":"test-key"},json=event)
            self.assertEqual(out.json()["sent"],1)
            self.assertEqual(client.get("/api/events",headers=headers).json()[0]["message"],"Test")
    def test_event_deduplication(self):
        e=server.Event(source_id="test",server=32,category="payday",message="Тест")
        self.assertFalse(server.publish(e)["duplicate"])
        self.assertTrue(server.publish(e)["duplicate"])
        with server.db() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM events").fetchone()[0],1)

if __name__=="__main__": unittest.main()
