import hashlib
import hmac
import json
import tempfile
import time
import unittest
import re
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
    def test_entrypoint_contract(self):
        html=(server.ROOT/"miniapp"/"index.html").read_text(encoding="utf8")
        self.assertIn("<title>Arizona Payday</title>",html)
        self.assertNotIn("GOLDLINE",html)
        ids=re.findall(r'\bid="([^"]+)"',html)
        self.assertEqual(len(ids),len(set(ids)))
        for script in ("app.js","live.js"):
            self.assertIn('src="'+script+'"',html)
            js=(server.ROOT/"miniapp"/script).read_text(encoding="utf8")
            refs=re.findall(r'\$\("([^"]+)"\)',js)
            self.assertFalse(set(refs)-set(ids),(script,set(refs)-set(ids)))
        self.assertIn('id="loadMore"',html)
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
        with patch.object(server,"TOKEN","test-token"), patch.object(server,"ADMIN_IDS",{555}), patch.object(server,"INGEST_KEY","test-key"), patch.object(server,"send_message",return_value=True), patch.object(server,"verify_delivery_configuration"), patch.object(server,"DELIVERY_ENABLED",True), TestClient(server.app) as client:
            self.assertEqual(client.get("/health").status_code,200)
            self.assertIn("<title>Arizona Payday</title>",client.get("/").text)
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
    def test_feed_categories_period_pagination_and_isolation(self):
        with patch.object(server,"TOKEN","test-token"), patch.object(server,"ADMIN_IDS",{555}), patch.object(server,"INGEST_KEY","test-key"), patch.object(server,"send_message",return_value=True) as send, patch.object(server,"verify_delivery_configuration"), patch.object(server,"DELIVERY_ENABLED",True), TestClient(server.app) as client:
            headers={"X-Telegram-Init-Data":self.sign()}
            other={"X-Telegram-Init-Data":self.sign(user=456)}
            self.assertEqual(client.get("/api/config").json()["app"],"arizona-payday")
            self.assertIn("case",client.get("/api/config").json()["categories"])
            self.assertEqual(client.get("/api/state",headers=headers).json()["telegramUser"]["id"],123)
            self.assertEqual(client.get("/api/summary",headers=headers).json()["total"],0)
            client.put("/api/profile",headers=headers,json={"server":32,"filters":{"case":True,"payday":False,"garbage":True}})
            client.put("/api/profile",headers=other,json={"server":31,"filters":{"case":True}})
            for source_id,category,sv in [("c1","case",32),("c2","case",32),("s1","stash",32),("s2","case",31),("r1","reward",32)]:
                r=client.post("/api/ingest",headers={"X-Ingest-Key":"test-key"},json={"source_id":source_id,"server":sv,"category":category,"message":source_id})
                self.assertEqual(r.status_code,200)
            self.assertEqual(send.call_count,3)
            s=client.get("/api/summary?days=1",headers=headers).json()
            self.assertEqual(s["total"],4)
            self.assertEqual(s["counts"]["case"],2)
            self.assertEqual(s["counts"]["stash"],1)
            self.assertEqual(s["counts"]["reward"],1)
            self.assertIsNotNone(s["lastReceivedAt"])
            rows=client.get("/api/events?category=case&limit=1",headers=headers).json()
            self.assertEqual(rows[0]["message"],"c2")
            prev=client.get("/api/events?category=case&before="+str(rows[0]["id"]),headers=headers).json()
            self.assertEqual([r["message"] for r in prev],["c1"])
            self.assertEqual([r["message"] for r in client.get("/api/events",headers=other).json()],["s2"])
            self.assertEqual(client.get("/api/events?category=bad",headers=headers).status_code,400)
            self.assertEqual(client.get("/api/events?days=0",headers=headers).status_code,422)
            self.assertEqual(client.get("/api/summary",headers={}).status_code,401)
            with server.db(True) as conn:
                conn.execute("UPDATE events SET at=? WHERE source_id='c1'",(server.now_ms()-2*server.DAY_MS,))
            self.assertEqual(client.get("/api/summary?days=1",headers=headers).json()["counts"]["case"],1)
            self.assertEqual(client.get("/api/summary?days=7",headers=headers).json()["counts"]["case"],2)
            conflict=client.post("/api/ingest",headers={"X-Ingest-Key":"test-key"},json={"source_id":"c2","server":32,"category":"case","message":"Changed"})
            self.assertEqual(conflict.status_code,409)
    def test_delivery_defaults_disabled_and_no_external_notification(self):
        with patch.object(server,"DELIVERY_ENABLED",False), patch.object(server,"send_message") as send:
            r=server.publish(server.Event(source_id="offline",server=32,category="case",message="Verified test"))
            self.assertFalse(r["deliveryEnabled"])
            self.assertEqual(r["sent"],0)
            send.assert_not_called()
    def test_forum_routing_and_preflight(self):
        mapping={k:i+2 for i,k in enumerate(server.CATEGORIES)}
        with self.assertRaises(RuntimeError): server.group_topics('{"payday":2}')
        with self.assertRaises(RuntimeError): server.group_topics(json.dumps({k:1 for k in server.CATEGORIES}))
        with patch.object(server,"GROUP_ID","test-forum"), patch.object(server,"TOPIC_MAP_RAW",json.dumps(mapping)), patch.object(server,"DELIVERY_ENABLED",True), patch.object(server,"send_message",return_value=True) as send:
            with patch.object(server,"telegram_request",side_effect=[{"id":42,"username":"payday_arz_bot"},{"title":"Arizona Payday","type":"supergroup","is_forum":True},{"status":"member"}]) as call:
                server.verify_delivery_configuration()
                self.assertEqual([x.args[0] for x in call.call_args_list],["getMe","getChat","getChatMember"])
            with patch.object(server,"telegram_request",side_effect=[{"id":42,"username":"payday_arz_bot"},{"title":"Arizona Payday | Сводки","type":"supergroup","is_forum":True}]):
                with self.assertRaises(RuntimeError): server.verify_delivery_configuration()
            with patch.object(server,"telegram_request",return_value={"id":42,"username":"OtherBot"}):
                with self.assertRaises(RuntimeError): server.verify_delivery_configuration()
            out=server.publish(server.Event(source_id="topic-demo",server=32,category="reward",message="Only test"))
            self.assertTrue(out["groupSent"])
            self.assertEqual(send.call_args.args[0],"test-forum")
            self.assertEqual(send.call_args.args[2],mapping["reward"])
            with patch.object(server,"TOPIC_MAP_RAW",""):
                send.reset_mock()
                out=server.publish(server.Event(source_id="topic-missing",server=32,category="reward",message="Only test"))
                self.assertFalse(out["groupSent"])
                send.assert_not_called()
    def test_event_deduplication(self):
        e=server.Event(source_id="test",server=32,category="payday",message="Тест")
        self.assertFalse(server.publish(e)["duplicate"])
        self.assertTrue(server.publish(e)["duplicate"])
        with server.db() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM events").fetchone()[0],1)

if __name__=="__main__": unittest.main()
