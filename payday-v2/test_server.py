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
    def test_event_deduplication(self):
        e=server.Event(source_id="test",server=32,category="payday",message="Тест")
        self.assertFalse(server.publish(e)["duplicate"])
        self.assertTrue(server.publish(e)["duplicate"])
        with server.db() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM events").fetchone()[0],1)

if __name__=="__main__": unittest.main()
