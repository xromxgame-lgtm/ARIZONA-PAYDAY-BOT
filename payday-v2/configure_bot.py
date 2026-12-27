"""Apply bot branding and menu button, not webhook or polling. Run only for owner's token."""
import json, os, sys
from urllib.request import Request, urlopen
from urllib.parse import urlparse
token=os.environ.get("PAYDAY_BOT_TOKEN","")
url=os.environ.get("PAYDAY_WEBAPP_URL","")
if not token or urlparse(url).scheme != "https" or not urlparse(url).hostname:
    sys.exit("Set PAYDAY_BOT_TOKEN and a public HTTPS PAYDAY_WEBAPP_URL.")
def call(method,body):
    try:
        req=Request("https://api.telegram.org/bot"+token+"/"+method,
                    data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
        with urlopen(req,timeout=15) as res:
            data=json.load(res)
        if not data.get("ok"): raise ValueError()
        return data["result"]
    except Exception:
        sys.exit("Telegram rejected "+method+"; check the token and configuration.")
bot=call("getMe",{})
if bot.get("username","").lower()!="payday_arz_bot":
    sys.exit("This token is not for @payday_arz_bot. No changes made.")
call("setMyName",{"name":"Arizona Payday"})
call("setMyDescription",{"description":"Arizona Payday — уведомления по серверам Arizona RP, фильтры событий, личный кабинет, внутренние баллы без денежной стоимости, кейсы, тайники и награды."})
call("setMyShortDescription",{"short_description":"PAYDAY • Серверы Arizona RP • PAYDAY CLUB"})
call("setChatMenuButton",{"menu_button":{"type":"web_app","text":"PAYDAY","web_app":{"url":url}}})
print("Name, description and Mini App menu configured for @payday_arz_bot.")
