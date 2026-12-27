/* Live adapter. No live writes or identity display before authenticated server response. */
(async()=>{
  const heading=$("preview"), gate=document.createElement("div");
  gate.className="auth-lock";
  const title=document.createElement("h2"), message=document.createElement("p");
  title.textContent="Arizona Payday"; message.textContent="Проверяем подключение…";
  gate.append(title,message);document.body.append(gate);
  const lock=(why)=>{
    message.textContent=why;
    const a=document.createElement("a");a.className="gold";a.href="https://t.me/payday_arz_bot";a.textContent="Открыть бота";
    gate.append(a);
  };
  let config;
  try{
    const r=await fetch("/api/config",{cache:"no-store"});
    if(!r.ok)throw Error("Сервер недоступен");
    config=await r.json();
    if(config.app!=="arizona-payday")throw Error("Неизвестный сервер");
  }catch(e){
    heading.textContent="ПРЕДПРОСМОТР · только локальные тестовые данные";
    if(tg?.initData){lock("Нет связи с сервером Arizona Payday. Реальные события недоступны.");return}
    gate.remove();
    return;
  }
  if(!tg?.initData||!config.telegramConfigured){lock("Для защищённого входа запусти Mini App через @payday_arz_bot. Реальные данные без авторизации недоступны.");return}
  async function api(path,method="GET",body){
    const r=await fetch("/api/"+path,{method,headers:{"Content-Type":"application/json","X-Telegram-Init-Data":tg.initData},body:body===undefined?undefined:JSON.stringify(body),cache:"no-store"});
    let data;try{data=await r.json()}catch{throw Error("Ошибка сервера")}
    if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"Сервер отклонил запрос");
    return data;
  }
  try{
    state=await api("state");
    user=state.telegramUser||null;
  }catch(e){lock(e.message);return}
  heading.textContent="TELEGRAM · защищённый вход";
  $("wheelDisclaimer").textContent="Только внутренние баллы AP. Нет оплаты, игровых денег или реальных призов.";
  $("nick").value=state.nick;$("uid").value=state.uid;
  save=function(){}; // Never persist live data in browser storage.
  let savedProfile, saving=false;
  const profilePayload=()=>({nick:state.nick,uid:state.uid,server:state.server,filters:{...state.filters},snow:state.snow,haptics:state.haptics});
  const canonical=p=>JSON.stringify({...p,filters:Object.fromEntries(Object.keys(labels).map(k=>[k,!!p.filters[k]]))});
  savedProfile=canonical(profilePayload());
  const baseRender=render;
  render=function(){
    baseRender();
    const configured=state.server&&Object.values(state.filters).some(Boolean);
    const changed=canonical(profilePayload())!==savedProfile;
    $("subscriptionStatus").textContent=changed?"Есть несохранённые настройки":configured?(config.deliveryEnabled?"Подписки сохранены":"Сохранены · рассылка отключена"):"Выключены";
    $("subscriptionStatus").classList.toggle("on",Boolean(configured&&!changed));
    $("adminEntry").hidden=!state.admin;
    if(saving)document.querySelectorAll("#filters button,#snowToggle,#hapticToggle,#changeServer,#saveFilters,#profileForm input,#profileForm select,#profileForm button,#serverList button").forEach(el=>el.disabled=true);
  };
  async function persist(){
    if(saving)throw Error("Подожди сохранения");
    const payload=profilePayload();saving=true;render();
    try{
      const result=await api("profile","PUT",payload);
      savedProfile=canonical({...payload,nick:result.nick,uid:result.uid,server:result.server,filters:result.filters,snow:result.snow,haptics:result.haptics});
      Object.assign(state,{nick:result.nick,uid:result.uid,server:result.server,filters:result.filters,snow:result.snow,haptics:result.haptics});
    }finally{
      saving=false;
      document.querySelectorAll("#filters button,#snowToggle,#hapticToggle,#changeServer,#saveFilters,#profileForm input,#profileForm select,#profileForm button,#serverList button").forEach(el=>el.disabled=false);
      render();
    }
  }
  $("profileForm").onsubmit=async e=>{
    e.preventDefault();const uid=$("uid").value.trim();
    if(uid&&!/^\d+$/.test(uid)){toast("UID должен состоять из цифр");return}
    state.nick=$("nick").value.trim();state.uid=uid;state.server=Number($("profileServer").value);
    try{await persist();await refreshAll();toast("Профиль сохранён")}catch(e){toast(e.message)}
  };
  $("saveFilters").onclick=async()=>{
    if(!state.server){toast("Выбери сервер");return}
    try{await persist();await refreshAll();toast(config.deliveryEnabled?"Подписки сохранены":"Подписки сохранены; рассылка пока отключена")}catch(e){toast(e.message)}
  };
  $("snowToggle").onclick=async()=>{
    const previous=state.snow;state.snow=!state.snow;updateSnow();render();
    try{await persist()}catch(e){state.snow=previous;updateSnow();render();toast(e.message)}
  };
  $("hapticToggle").onclick=async()=>{
    const previous=state.haptics;state.haptics=!state.haptics;render();
    try{await persist()}catch(e){state.haptics=previous;render();toast(e.message)}
  };
  drawServerList=function(){
    const q=$("serverSearch").value.trim().toLowerCase();$("serverList").replaceChildren();
    names.filter(([n,name])=>!q||name.toLowerCase().includes(q)||String(n)===q).forEach(([n,name])=>{
      const b=document.createElement("button");b.className="server-option"+(n===state.server?" selected":"");b.textContent=name;
      b.onclick=async()=>{
        let previous=state.server;state.server=n;
        try{await persist();$("serverDialog").close();await refreshAll();toast("Сервер сохранён")}catch(e){state.server=previous;render();toast(e.message)}
      };
      $("serverList").append(b);
    });
  };
  $("serverSearch").oninput=drawServerList;
  let feedGeneration=0, summaryGeneration=0, cursor=null, feedLoading=false;
  const empty=(target,text)=>{target.replaceChildren();target.textContent=text};
  function renderRows(target,rows){
    rows.forEach(item=>{
      const row=document.createElement("div"),date=document.createElement("small"),msg=document.createElement("div");
      row.className="eventline";
      date.textContent=(labels[item.category]?.[0]||"Событие")+" · "+new Date(item.at).toLocaleString("ru-RU");
      msg.textContent=item.message;
      row.append(date,msg);target.append(row);
    });
  }
  async function loadFeed(more=false){
    if(more&&(feedLoading||!cursor))return;
    let generation=++feedGeneration;
    feedLoading=true;$("loadMore").disabled=true;$("feed").setAttribute("aria-busy","true");
    const qs=new URLSearchParams({category:$("feedCategory").value,days:$("feedDays").value,limit:"20"});
    if(more)qs.set("before",String(cursor));
    try{
      const rows=await api("events?"+qs);
      if(generation!==feedGeneration)return;
      if(!more)$("feed").replaceChildren();
      if(!rows.length&&!more)empty($("feed"),state.server?"Подтверждённых событий за этот период нет.":"Сначала выбери сервер.");
      else renderRows($("feed"),rows);
      cursor=rows.length?rows[rows.length-1].id:null;
      $("loadMore").hidden=rows.length!==20;
    }catch(e){
      if(generation!==feedGeneration)return;
      if(!more){cursor=null;empty($("feed"),e.message);$("loadMore").hidden=true}
      else toast(e.message);
    }finally{
      if(generation===feedGeneration){feedLoading=false;$("loadMore").disabled=false;$("feed").setAttribute("aria-busy","false")}
    }
  }
  async function loadSummary(){
    let generation=++summaryGeneration;
    try{
      const [result,home]=await Promise.all([api("summary?days="+$("feedDays").value),api("events?limit=2&days=30")]);
      if(generation!==summaryGeneration)return;
      $("summaryTotal").textContent=result.server?String(result.total):"—";
      $("sourceStatus").textContent=!result.server?"Выбери сервер":result.lastReceivedAt?"Есть полученные отчёты":result.sourceConfigured?"Источник настроен; отчётов ещё нет":"Нет настроенного игрового источника";
      $("lastReport").textContent=result.lastReceivedAt?new Date(result.lastReceivedAt).toLocaleString("ru-RU"):"Нет подтверждённых данных";
      $("summaryCounts").replaceChildren();
      if(result.server)Object.entries(labels).forEach(([key,[caption]])=>{
        const row=document.createElement("div"),name=document.createElement("span"),count=document.createElement("b");
        name.textContent=caption;count.textContent=String(result.counts[key]??0);row.append(name,count);$("summaryCounts").append(row);
      });
      $("homeFeed").replaceChildren();
      if(home.length)renderRows($("homeFeed"),home);
      else empty($("homeFeed"),"Новых подтверждённых событий пока нет.");
    }catch(e){
      if(generation!==summaryGeneration)return;
      $("summaryTotal").textContent="—";$("sourceStatus").textContent="Нет связи с сервером";$("summaryCounts").replaceChildren();
      $("lastReport").textContent="Не удалось проверить";empty($("homeFeed"),e.message);
    }
  }
  async function refreshAll(){await Promise.all([loadFeed(),loadSummary()])}
  $("refreshFeed").onclick=()=>loadFeed();
  $("summaryRefresh").onclick=()=>loadSummary();
  $("loadMore").onclick=()=>loadFeed(true);
  $("feedCategory").onchange=()=>loadFeed();
  $("feedDays").onchange=refreshAll;
  $("spin").onclick=async()=>{
    if(spinning||remaining()||saving)return;spinning=true;updateTimer();haptic();
    try{
      const result=await api("spin","POST");rotation+=360*5+((360-result.index*45-(rotation%360))%360);
      $("wheel").style.transform="rotate("+rotation+"deg)";
      // Preserve a potentially unsaved profile while updating only spin values.
      Object.assign(state,{balance:result.state.balance,lastSpin:result.state.lastSpin,history:result.state.history});
      updateTimer();
      setTimeout(()=>{spinning=false;render();toast("+"+result.amount+" внутренних AP")},matchMedia("(prefers-reduced-motion: reduce)").matches?150:4100)
    }catch(e){spinning=false;try{const fresh=await api("state");Object.assign(state,{balance:fresh.balance,lastSpin:fresh.lastSpin,history:fresh.history})}catch{}render();toast(e.message)}
  };
  names.forEach(([n,name])=>$("eventServer").add(new Option(name,n)));
  $("adminOpen").onclick=()=>{if(state.admin)$("adminDialog").showModal()};
  $("adminClose").onclick=()=>$("adminDialog").close();
  let pendingEvent=null;
  $("adminForm").onsubmit=async e=>{
    e.preventDefault();const button=e.target.querySelector("button[type=submit]");
    const event={server:Number($("eventServer").value),category:$("eventCategory").value,message:$("eventMessage").value.trim()};
    if(!event.message)return;
    // Preserve source ID on retry after timeout to prevent duplicate publication.
    if(!pendingEvent||JSON.stringify(pendingEvent.payload)!==JSON.stringify(event))pendingEvent={payload:event,id:crypto.randomUUID()};
    if(!confirm("Опубликовать подтверждённый общий отчёт? Сервер #"+event.server+", категория: "+(labels[event.category]?.[0]||event.category)+"\n\n"+event.message+"\n\nПодписчики и настроенная группа могут получить уведомление."))return;
    button.disabled=true;
    try{
      const r=await api("admin/events","POST",{source_id:pendingEvent.id,...event});
      pendingEvent=null;$("adminDialog").close();$("eventMessage").value="";await refreshAll();
      toast(r.duplicate?"Отчёт уже принят. Повторная рассылка не запускалась.":!r.deliveryEnabled?"Отчёт сохранён, рассылка отключена.":"Отчёт принят. Доставлено: "+r.sent+", ошибок: "+r.failed+(r.groupSent===false?". В группу не доставлен.":""));
    }catch(e){toast(e.message)}finally{button.disabled=false}
  };
  render();updateSnow();gate.remove();await refreshAll();
})();
