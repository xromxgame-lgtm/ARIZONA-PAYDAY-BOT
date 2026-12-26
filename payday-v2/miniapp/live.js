/* Real server adapter. Sites preview is kept separate from this deployment. */
(async()=>{
  const heading=$("preview");
  let config;
  try {
    const r=await fetch("/api/config", {cache:"no-store"});
    if(!r.ok)throw new Error();
    config=await r.json();
    if(!config.goldline)return;
  } catch {
    heading.textContent="ПРЕДПРОСМОТР · данные на этом устройстве";
    return;
  }
  function lock(message){
    const cover=document.createElement("div");
    cover.className="auth-lock";
    const title=document.createElement("h2");title.textContent="ARZ GOLDLINE PAYDAY";
    const p=document.createElement("p");p.textContent=message;
    const a=document.createElement("a");a.className="gold";a.href="https://t.me/payday_arz_bot";a.textContent="Открыть Telegram";
    cover.append(title,p,a);document.body.append(cover);
  }
  if(!tg?.initData||!config.telegramConfigured){lock("Для входа в настоящий GOLDLINE открой Mini App через @payday_arz_bot.");return}
  async function api(path,method="GET",body){
    const r=await fetch("/api/"+path,{method,headers:{"Content-Type":"application/json","X-Telegram-Init-Data":tg.initData},body:body===undefined?undefined:JSON.stringify(body),cache:"no-store"});
    let data;try{data=await r.json()}catch{throw Error("Ошибка сервера")}
    if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"Сервер отклонил запрос");
    return data;
  }
  try{state=await api("state")}catch(e){lock(e.message);return}
  heading.textContent="TELEGRAM · защищённое подключение";
  $("wheelDisclaimer").textContent="Бесплатные GL — внутренние баллы без денежной стоимости.";
  $("nick").value=state.nick;$("uid").value=state.uid;
  render();updateSnow();
  const baseRender=render;
  render=function(){baseRender();$("subscriptionStatus").textContent=state.server&&Object.values(state.filters).some(Boolean)?"Подписка настроена":"Выключены";$("adminEntry").hidden=!state.admin};
  function profilePayload(){return {nick:state.nick,uid:state.uid,server:state.server,filters:state.filters,snow:state.snow,haptics:state.haptics}}
  async function persist(){await api("profile","PUT",profilePayload());}
  save=function(){}; // In live mode nothing is stored in localStorage.
  $("profileForm").onsubmit=async e=>{e.preventDefault();const uid=$("uid").value.trim();if(uid&&!/^\d+$/.test(uid)){toast("UID должен состоять из цифр");return}
    state.nick=$("nick").value.trim();state.uid=uid;state.server=Number($("profileServer").value);
    try{await persist();render();await loadFeed();toast("Профиль сохранён")}catch(e){toast(e.message)}};
  $("saveFilters").onclick=async()=>{if(!state.server){toast("Выбери сервер");return}try{await persist();render();await loadFeed();toast("Подписки сохранены")}catch(e){toast(e.message)}};
  $("snowToggle").onclick=async()=>{state.snow=!state.snow;updateSnow();render();try{await persist()}catch(e){toast(e.message)}};
  $("hapticToggle").onclick=async()=>{state.haptics=!state.haptics;render();try{await persist()}catch(e){toast(e.message)}};
  drawServerList=function(){const q=$("serverSearch").value.trim().toLowerCase();$("serverList").replaceChildren();names.filter(([n,name])=>!q||name.toLowerCase().includes(q)||String(n)===q).forEach(([n,name])=>{const b=document.createElement("button");b.className="server-option"+(n===state.server?" selected":"");b.textContent=name;b.onclick=async()=>{let previous=state.server;state.server=n;try{await persist();$("serverDialog").close();render();await loadFeed();toast("Сервер сохранён")}catch(e){state.server=previous;toast(e.message)}};$("serverList").append(b)})};
  $("serverSearch").oninput=drawServerList;
  async function loadFeed(){
    try {
      const entries=await api("events");
      for (const [id,rows] of [["feed",entries],["homeFeed",entries.slice(0,2)]]) {
        const target=$(id);target.replaceChildren();
        if(!rows.length){target.textContent="Подтверждённых событий пока нет.";continue}
        rows.forEach(item=>{const row=document.createElement("div"),date=document.createElement("small"),msg=document.createElement("div");row.className="eventline";date.textContent=(labels[item.category]?.[0]||"Событие")+" · "+new Date(item.at).toLocaleString("ru-RU");msg.textContent=item.message;row.append(date,msg);target.append(row)});
      }
    } catch(e){$("feed").textContent=e.message;$("homeFeed").textContent=e.message}

  }
  $("refreshFeed").onclick=loadFeed;await loadFeed();
  $("spin").onclick=async()=>{
    if(spinning||remaining())return;spinning=true;updateTimer();haptic();
    try{const result=await api("spin","POST");rotation+=360*5+((360-result.index*45-(rotation%360))%360);$("wheel").style.transform="rotate("+rotation+"deg)";state=result.state;updateTimer();
      setTimeout(()=>{spinning=false;render();toast("+"+result.amount+" GL")},matchMedia("(prefers-reduced-motion: reduce)").matches?150:4100)}
    catch(e){spinning=false;try{state=await api("state")}catch{}render();toast(e.message)}
  };
  names.forEach(([n,name])=>$("eventServer").add(new Option(name,n)));
  $("adminOpen").onclick=()=>{if(state.admin)$("adminDialog").showModal()};
  $("adminClose").onclick=()=>$("adminDialog").close();
  $("adminForm").onsubmit=async e=>{
    e.preventDefault();const button=e.target.querySelector("button[type=submit]");button.disabled=true;
    try{const r=await api("admin/events","POST",{source_id:crypto.randomUUID(),server:Number($("eventServer").value),category:$("eventCategory").value,message:$("eventMessage").value.trim()});$("adminDialog").close();$("eventMessage").value="";await loadFeed();toast("Событие опубликовано. Доставлено: "+r.sent+", ошибок: "+r.failed)}
    catch(e){toast(e.message)}finally{button.disabled=false}
  };
  render();
})();
