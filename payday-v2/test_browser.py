import hashlib,hmac,json,os,socket,subprocess,tempfile,time,urllib.request
from urllib.parse import urlencode
from pathlib import Path
from playwright.sync_api import sync_playwright
import server

def signed(token):
    fields={"user":json.dumps({"id":123,"first_name":"Test","last_name":"Player"}),"auth_date":str(int(time.time()))}
    check="\n".join(f"{k}={v}" for k,v in sorted(fields.items()))
    key=hmac.new(b"WebAppData",token.encode(),hashlib.sha256).digest()
    fields["hash"]=hmac.new(key,check.encode(),hashlib.sha256).hexdigest()
    return urlencode(fields)

with tempfile.TemporaryDirectory() as t:
    os.environ.update(PAYDAY_DB_PATH=str(Path(t)/"db.sqlite"),PAYDAY_BOT_TOKEN="test-only",PAYDAY_INGEST_KEY="test-key",PAYDAY_ADMIN_IDS="",PAYDAY_ENABLE_DELIVERY="0",PAYDAY_GROUP_ID="",PAYDAY_GROUP_TOPIC_IDS="")
    server.DB=os.environ["PAYDAY_DB_PATH"]
    server.init_db()
    with server.db(True) as conn:
        server.ensure_user(conn,123)
        conn.execute("UPDATE users SET server=32 WHERE id=123")
        conn.execute("INSERT INTO events(source_id,server,category,message,at) VALUES(?,?,?,?,?)",("test-event",32,"case","Local test report",server.now_ms()))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    proc=subprocess.Popen(["python","-m","uvicorn","server:app","--port",str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=os.environ)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(base+"/health",timeout=0.2).close()
                break
            except Exception: time.sleep(.1)
        else: raise RuntimeError("Local server unavailable")
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or None,headless=True)
            context=browser.new_context(viewport={"width":390,"height":844})
            page=context.new_page()
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            init=signed("test-only")
            sdk="window.Telegram={WebApp:{initData:"+json.dumps(init)+",ready(){},expand(){},setHeaderColor(){},setBackgroundColor(){}}};"
            page.route("https://telegram.org/js/telegram-web-app.js",lambda route:route.fulfill(status=200,content_type="application/javascript",body=sdk))
            page.goto(base)
            page.wait_for_function("!document.querySelector('.auth-lock') && document.getElementById('preview').textContent.includes('защищённый')")
            assert page.locator("#hello").inner_text()=="Привет, Test"
            page.locator(".bottom [data-page=payday]").click()
            page.wait_for_function("document.getElementById('summaryTotal').textContent === '1'")
            assert "Local test report" in page.locator("#feed").inner_text()
            page.select_option("#feedCategory","stash")
            page.wait_for_function("document.getElementById('feed').textContent.includes('Подтверждённых событий')")
            page.select_option("#feedCategory","case")
            page.wait_for_function("document.getElementById('feed').textContent.includes('Local test report')")
            page.get_by_role("switch",name="Кейсы").click()
            assert "несохранённые" in page.locator("#subscriptionStatus").inner_text()
            page.locator("#saveFilters").click()
            page.wait_for_function("document.getElementById('subscriptionStatus').textContent === 'Сохранены · рассылка отключена'")
            page.locator(".bottom [data-page=profile]").click()
            page.locator("#nick").fill("Test_Nick")
            page.locator("#uid").fill("987")
            page.locator("#profileForm button").click()
            page.wait_for_function("document.getElementById('hello').textContent === 'Привет, Test_Nick'")
            page.reload();page.wait_for_function("document.getElementById('hello').textContent === 'Привет, Test_Nick'")
            assert page.locator("#preview").inner_text()=="TELEGRAM · защищённый вход"
            assert not errors,errors
            # A browser unauthenticated outside Telegram must never show real events.
            outsider=browser.new_page()
            outsider.route("https://telegram.org/js/telegram-web-app.js",lambda route:route.fulfill(status=200,content_type="application/javascript",body=""))
            outsider.goto(base)
            outsider.wait_for_function("!!document.querySelector('.auth-lock a')")
            assert "Local test report" not in outsider.locator("body").inner_text()
            # Static preview outside Telegram is explicitly offline; never fake live data.
            preview=browser.new_page()
            preview.route("https://telegram.org/js/telegram-web-app.js",lambda route:route.fulfill(status=200,content_type="application/javascript",body=""))
            preview.route("**/api/config",lambda route:route.fulfill(status=404,body="not found"))
            preview.goto(base)
            preview.wait_for_function("document.getElementById('preview').textContent.includes('локальные')")
            assert "Local test report" not in preview.locator("body").inner_text()
            browser.close()
            print("PASS: actual mobile entrypoint, signed test Telegram identity, event counts, category filtering, persisted settings/profile, unauthenticated lock, explicit offline preview")
    finally:proc.terminate();proc.wait(timeout=5)
