const tg=window.Telegram?.WebApp; if(tg){tg.ready();tg.expand();}
const initData=tg?.initData||"";let player=null,isOwner=false;
const headers={"Content-Type":"application/json","X-Telegram-Init-Data":initData};
const $=id=>document.getElementById(id);
function message(t){$("message").textContent=t}
async function api(url,opts={}){const r=await fetch(url,{...opts,headers:{...headers,...(opts.headers||{})}});const d=await r.json();if(!r.ok)throw new Error(d.error||"Ошибка запроса");return d}
function showApp(data){player=data.player;isOwner=!!data.is_owner;$("gate").hidden=true;$("app").hidden=false;$("nav").hidden=false;renderPlayer();$("profileInfo").textContent=`ID: ${player.user_id} · @${player.username||"unknown"} · Фракция: ${player.faction}`;if(isOwner){$("admin").hidden=false;loadAdmin()}}
function renderPlayer(){const name=player.first_name||player.username||"PLAYER";$("playerName").textContent=name.toUpperCase();$("playerFaction").textContent="FACTION: "+player.faction;$("level").textContent=player.level;$("xp").textContent=player.xp+" XP";$("coins").textContent=player.coins+" ◈";$("progress").style.width=(player.xp%500)/5+"%"}
async function boot(){if(!initData){message("Открой приложение через Telegram-бота.");return}try{const d=await api("/api/me");showApp(d)}catch(e){if(e.message==="Открой AFTERLIFE через Telegram")message(e.message);else message("Нужен код приглашения для входа.")}}
$("enter").onclick=async()=>{try{const d=await api("/api/enter",{method:"POST",body:JSON.stringify({invite:$("invite").value})});showApp(d)}catch(e){message(e.message)}};
document.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>{document.querySelectorAll("[data-tab]").forEach(x=>x.classList.toggle("active",x===b));document.querySelectorAll(".view").forEach(v=>v.hidden=true);$("view-"+b.dataset.tab).hidden=false;if(b.dataset.tab==="leaderboard")loadRanking()});
document.querySelectorAll("[data-faction]").forEach(b=>b.onclick=async()=>{try{const d=await api("/api/faction",{method:"POST",body:JSON.stringify({faction:b.dataset.faction})});player=d.player;renderPlayer()}catch(e){alert(e.message)}});
document.querySelectorAll("[data-mission]").forEach(b=>b.onclick=async()=>{try{const d=await api("/api/mission",{method:"POST",body:JSON.stringify({key:b.dataset.mission})});player=d.player;renderPlayer();b.textContent="ВЫПОЛНЕНО";b.disabled=true}catch(e){alert(e.message)}});
async function loadRanking(){try{const d=await api("/api/leaderboard");$("ranking").innerHTML=d.players.map((p,i)=>`<div class="rankrow"><span>${i+1}. ${p.first_name||p.username||"PLAYER"} · ${p.faction}</span><b>${p.xp} XP</b></div>`).join("")||"Пока нет игроков"}catch(e){$("ranking").textContent=e.message}}
async function loadAdmin(){try{const d=await api("/api/admin");$("adminStats").textContent=`Игроков: ${d.players} · Активных кодов: ${d.invites.length}`}catch(e){$("adminStats").textContent=e.message}}
$("makeInvite").onclick=async()=>{try{const d=await api("/api/admin/invite",{method:"POST",body:JSON.stringify({code:$("newCode").value,uses:10})});$("adminStats").textContent=`Создан код ${d.code} · использований: ${d.uses}`;$("newCode").value=""}catch(e){alert(e.message)}};
boot();
  
