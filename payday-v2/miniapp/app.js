"use strict";
const tg=window.Telegram?.WebApp;
const $=id=>document.getElementById(id);
const defaults={nick:"",uid:"",server:0,snow:true,haptics:true,filters:{payday:true,business:false,auction:false,discount:false,case:false,stash:false,reward:false,news:false},balance:0,lastSpin:0,history:[]};
let state;try{state={...defaults,...JSON.parse(localStorage.getItem("arizona-payday-preview-v21")||"{}")};state.filters={...defaults.filters,...state.filters};}catch{state=structuredClone(defaults)}
let user=null; // Identity is assigned only after verification by backend.
try{tg?.ready();tg?.expand();tg?.setHeaderColor("#0b0b0d");tg?.setBackgroundColor("#0b0b0d");}catch{}
const names=Array.from({length:36},(_,i)=>[i+1,"Сервер #"+String(i+1).padStart(2,"0")]);
const labels={payday:["PAYDAY","Основные события сервера"],business:["Бизнесы","Продажи и изменения бизнеса"],auction:["Аукционы","События аукционов"],discount:["Скидки","Обновления специальных предложений"],case:["Кейсы","Подтверждённые события о кейсах"],stash:["Тайники","Подтверждённые события о тайниках"],reward:["Награды","Подтверждённые сообщения о наградах"],news:["Новости","Обновления проекта"]};
const prizes=[5,10,15,25,5,10,50,20];
let rotation=0,spinning=false,toastTimer;
function save(){if(tg?.initData)return;try{localStorage.setItem("arizona-payday-preview-v21",JSON.stringify(state));}catch{}}
function haptic(){if(state.haptics)try{tg?.HapticFeedback?.selectionChanged()}catch{}}
function toast(msg){clearTimeout(toastTimer);$("toast").textContent=msg;$("toast").classList.add("show");toastTimer=setTimeout(()=>$("toast").classList.remove("show"),3000)}
function page(name){if(!document.querySelector('[data-screen="'+name+'"]'))return;document.querySelectorAll("[data-screen]").forEach(el=>el.classList.toggle("active",el.dataset.screen===name));document.querySelectorAll(".bottom button").forEach(el=>{let yes=el.dataset.page===name;el.classList.toggle("active",yes);if(yes)el.setAttribute("aria-current","page");else el.removeAttribute("aria-current")});window.scrollTo(0,0);haptic();render()}
document.addEventListener("click",e=>{const b=e.target.closest("[data-page]");if(b)page(b.dataset.page)});
function serverLabel(){return names.find(n=>n[0]===Number(state.server))?.[1]||"Не выбран"}
function makeSwitch(b,checked,fn){b.setAttribute("aria-checked",String(checked));b.onclick=()=>{fn(!checked);haptic();render()}}
function setText(id,value){$(id).textContent=value}
function render(){
const display=state.nick||user?.first_name||"";
setText("hello",display?"Привет, "+display:"Добро пожаловать");setText("avatar",display?display.slice(0,2).toUpperCase():"AP");setText("bigAvatar",$("avatar").textContent);setText("tgName",user?[user.first_name,user.last_name].filter(Boolean).join(" "):"Гость Arizona Payday");setText("tgId",user?"Telegram ID: "+user.id:"Telegram не подключён");
setText("homeServer",serverLabel());setText("paydayServer",serverLabel());["homeBalance","clubBalance","profileBalance"].forEach(id=>setText(id,state.balance+" AP"));setText("spinCount",state.history.length);
$("subscriptionStatus").textContent=state.server&&Object.values(state.filters).some(Boolean)?"Настроены локально":"Выключены";$("subscriptionStatus").classList.toggle("on",Boolean(state.server&&Object.values(state.filters).some(Boolean)));
$("snowToggle").setAttribute("aria-checked",String(state.snow));$("hapticToggle").setAttribute("aria-checked",String(state.haptics));
$("filters").replaceChildren();Object.entries(labels).forEach(([key,[title,sub]])=>{const row=document.createElement("div");row.className="setting";const txt=document.createElement("div"),b=document.createElement("b"),s=document.createElement("small"),sw=document.createElement("button");b.textContent=title;s.textContent=sub;txt.append(b,s);sw.className="switch";sw.setAttribute("role","switch");sw.setAttribute("aria-label",title);makeSwitch(sw,state.filters[key],val=>{state.filters[key]=val;save()});row.append(txt,sw);$("filters").append(row)});
$("history").replaceChildren();if(!state.history.length){const d=document.createElement("div");d.className="history-empty";d.textContent="Ты пока не вращал колесо."; $("history").append(d)}else state.history.slice(0,20).forEach(item=>{const row=document.createElement("div"),title=document.createElement("div"),b=document.createElement("b"),s=document.createElement("small"),v=document.createElement("b");row.className="setting";b.textContent="Демо-колесо";s.textContent=new Date(item.at).toLocaleString("ru-RU");v.className="gold-text";v.textContent="+"+item.amount+" AP";title.append(b,s);row.append(title,v);$("history").append(row)});
$("profileServer").value=String(state.server);updateTimer()
}
function fillServers(){const sel=$("profileServer");[ [0,"Не выбран"],...names].forEach(([n,name])=>sel.add(new Option(name,n)));$("nick").value=state.nick;$("uid").value=state.uid;sel.value=String(state.server)}
function drawServerList(){const query=$("serverSearch").value.trim().toLowerCase();$("serverList").replaceChildren();names.filter(([n,name])=>!query||name.toLowerCase().includes(query)||String(n)===query).forEach(([n,name])=>{const b=document.createElement("button");b.className="server-option"+(n===state.server?" selected":"");b.textContent=name;b.onclick=()=>{state.server=n;save();$("serverDialog").close();render();toast("Сервер сохранён")};$("serverList").append(b)})}
$("changeServer").onclick=()=>{$("serverSearch").value="";drawServerList();$("serverDialog").showModal()};$("serverSearch").oninput=drawServerList;$("closeDialog").onclick=()=>$("serverDialog").close();
$("profileForm").onsubmit=e=>{e.preventDefault();const uid=$("uid").value.trim();if(uid&&!/^\d+$/.test(uid)){toast("UID должен состоять из цифр");return}state.nick=$("nick").value.trim();state.uid=uid;state.server=Number($("profileServer").value);save();render();toast("Профиль сохранён на устройстве")};
$("saveFilters").onclick=()=>{if(!state.server){toast("Сначала выбери сервер");return}save();toast("Фильтры сохранены. Реальные уведомления ещё не подключены")};$("refreshFeed").onclick=()=>toast("Источник событий пока не подключён");
function updateSnow(){$("snow").replaceChildren();if(!state.snow)return;for(let i=0;i<22;i++){const el=document.createElement("i");el.className="flake";const size=1+Math.random()*2.5;el.style.cssText="left:"+Math.random()*100+"%;width:"+size+"px;height:"+size+"px;animation-duration:"+(7+Math.random()*12)+"s;animation-delay:-"+Math.random()*18+"s";$("snow").append(el)}}
$("snowToggle").onclick=()=>{state.snow=!state.snow;save();updateSnow();render()};$("hapticToggle").onclick=()=>{state.haptics=!state.haptics;save();render();haptic()};
prizes.forEach((n,i)=>{const el=document.createElement("div");el.className="prize";el.style.transform="rotate("+(i*45)+"deg)";el.textContent=n+" AP";$("prizeLabels").append(el)});
function remaining(now=Date.now()){return Math.max(0,900000-(now-state.lastSpin))}
function updateTimer(){const seconds=Math.ceil(remaining()/1000);setText("timer",String(Math.floor(seconds/60)).padStart(2,"0")+":"+String(seconds%60).padStart(2,"0"));setText("timerLabel",spinning?"Колесо вращается":seconds?"До следующего вращения":"Попытка доступна");$("spin").disabled=spinning||seconds>0}
$("spin").onclick=()=>{if(spinning||remaining())return;spinning=true;let selected=crypto.getRandomValues(new Uint32Array(1))[0]%8;const amount=prizes[selected];rotation+=360*5+((360-selected*45-(rotation%360))%360);$("wheel").style.transform="rotate("+rotation+"deg)";const at=Date.now();state.lastSpin=at;state.balance+=amount;state.history.unshift({amount,at});state.history=state.history.slice(0,100);save();updateTimer();haptic();setTimeout(()=>{spinning=false;render();toast("+"+amount+" тестовых AP!");try{if(state.haptics)tg?.HapticFeedback?.notificationOccurred("success")}catch{}},matchMedia("(prefers-reduced-motion: reduce)").matches?150:4100)};
Object.entries(labels).forEach(([key,[title]])=> $("feedCategory").add(new Option(title,key))); $("summaryRefresh").onclick=()=>toast("Нет подключённого источника"); $("feedCategory").onchange=$("feedDays").onchange=()=>toast("Нет подключённого источника");
fillServers();render();updateSnow();setInterval(updateTimer,1000);
