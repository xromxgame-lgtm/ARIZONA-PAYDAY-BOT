"""Prepare existing Telegram group branding. Dry-run by default; no polling or new group."""
import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

parser=argparse.ArgumentParser()
parser.add_argument("--apply",action="store_true",help="Set title, description and avatar")
parser.add_argument("--pin",action="store_true",help="Also send and pin one welcome message")
parser.add_argument("--topics",action="store_true",help="Also create new topics; only run once on an empty forum")
args=parser.parse_args()
token=os.getenv("PAYDAY_BOT_TOKEN","")
group=os.getenv("PAYDAY_GROUP_ID","")
if not token or not group:
    sys.exit("Set PAYDAY_BOT_TOKEN and exact PAYDAY_GROUP_ID in secret environment.")
def call(method,body,ctype="application/json"):
    try:
        data=body if isinstance(body,bytes) else json.dumps(body).encode()
        req=Request("https://api.telegram.org/bot"+token+"/"+method,data=data,headers={"Content-Type":ctype})
        with urlopen(req,timeout=20) as res:
            data=json.load(res)
        if not data.get("ok"): raise ValueError()
        return data["result"]
    except Exception:
        sys.exit("Telegram rejected "+method+". No token or request URL printed. Review completed operations before retry.")
bot=call("getMe",{})
if bot.get("username","").lower()!="payday_arz_bot":
    sys.exit("Token is not @payday_arz_bot. No group changes made.")
chat=call("getChat",{"chat_id":group})
if chat["type"] not in ("group","supergroup"):
    sys.exit("Target is not a group. No changes made.")
member=call("getChatMember",{"chat_id":chat["id"],"user_id":bot["id"]})
if member.get("status") not in ("administrator","creator"):
    sys.exit("Bot needs administrator rights. No changes made.")
for enabled,right in [(True,"can_change_info"),(args.pin,"can_pin_messages"),(args.topics,"can_manage_topics")]:
    if enabled and member.get("status")!="creator" and not member.get(right):
        sys.exit("Missing permission "+right+". No changes made.")
if args.topics and not chat.get("is_forum"):
    sys.exit("Target group has no forum topics enabled. No changes made.")
title="ARZ GOLDLINE PAYDAY"
desc="🐺 ARZ GOLDLINE PAYDAY\nPAYDAY • События Arizona RP • Фильтры серверов\n⚡ Личный кабинет и GOLDLINE CLUB\n🤖 Бот: @payday_arz_bot"
avatar=Path(__file__).parent/"branding"/"telegram-avatar.jpg"
if not avatar.is_file(): sys.exit("Avatar file missing")
print("Group:", chat["title"], chat["id"], "| New title:",title)
print("Bot admin rights verified. Avatar:",avatar.name)
if not args.apply: sys.exit("Dry-run only. Run with --apply to change branding.")
call("setChatTitle",{"chat_id":chat["id"],"title":title})
call("setChatDescription",{"chat_id":chat["id"],"description":desc})
boundary="----goldline"+uuid.uuid4().hex
parts=[f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat['id']}\r\n".encode(),
       f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"telegram-avatar.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".encode(),
       avatar.read_bytes(),f"\r\n--{boundary}--\r\n".encode()]
call("setChatPhoto",b"".join(parts),"multipart/form-data; boundary="+boundary)
print("Group title, description and avatar updated.")
if args.topics:
    for topic in ["📢 Новости GOLDLINE","⚡ PAYDAY","🏢 Бизнесы","🏷 Скидки","🎁 Розыгрыши","🐺 GOLDLINE CLUB","💬 Общение","🛠 Поддержка"]:
        result=call("createForumTopic",{"chat_id":chat["id"],"name":topic})
        print("Topic created:",topic,result.get("message_thread_id"))
if args.pin:
    msg=call("sendMessage",{"chat_id":chat["id"],"text":"🐺 ARZ GOLDLINE PAYDAY\n\nДобро пожаловать в GOLDLINE!\n• Выбирай свой сервер и фильтры уведомлений.\n• Настраивай профиль игрового персонажа.\n• Получай внутренние баллы GL в бесплатном колесе.\n• Проверяй подтверждённые события PAYDAY.\n\nБаллы GL не имеют денежной стоимости.","reply_markup":{"inline_keyboard":[[{"text":"Открыть GOLDLINE","url":"https://t.me/payday_arz_bot"}]]}})
    call("pinChatMessage",{"chat_id":chat["id"],"message_id":msg["message_id"],"disable_notification":True})
    print("Welcome message sent and pinned.")
print("Verified title:",call("getChat",{"chat_id":chat["id"]})["title"])
