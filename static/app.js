const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); }
const initData = tg?.initData || "";
const $ = id => document.getElementById(id);
let player = null;
const headers = {"Content-Type":"application/json","X-Telegram-Init-Data":initData};

function showMessage(text){ $("message").textContent = text; }
async function api(url, options={}) {
  const response = await fetch(url, {...options, headers:{...headers,...(options.headers||{})}});
  const data = await response.json().catch(()=>({error:"Сервер вернул некорректный ответ."}));
  if(!response.ok) throw new Error(data.error || "Ошибка запроса");
  return data;
}
function renderPlayer(){
  if(!player) return;
  $("playerName").textContent = (player.first_name || player.username || "PLAYER").toUpperCase();
  $("playerFaction").textContent = "FACTION: " + player.faction;
  $("level").textContent = player.level;
  $("xp").textContent = player.xp + " XP";
  $("coins").textContent = player.coins + " ◈";
  $("progress").style.width = (player.xp % 500) / 5 + "%";
}
async function showApp(data){
  player = data.player;
  $("gate").hidden = true;
  $("app").hidden = false;
  $("profileInfo").textContent = "ID: " + player.user_id + " · @" + (player.username || "player");
  renderPlayer();
  if(data.is_owner){ $("admin").hidden = false; await loadAdmin(); }
}
async function boot(){
  const params = new URLSearchParams(location.search);
  if(params.get("invite")) $("invite").value = params.get("invite");
  if(!initData){ showMessage("Открой приложение через кнопку в Telegram-боте."); return; }
  try { await showApp(await api("/api/me")); }
  catch(e){
    if(e.message.includes("приглаш")) showMessage(e.message);
    else showMessage(e.message);
  }
}
$("enter").addEventListener("click", async()=>{
  try { await showApp(await api("/api/enter",{method:"POST",body:JSON.stringify({invite:$("invite").value})})); }
  catch(e){ showMessage(e.message); }
});
document.querySelectorAll("[data-tab]").forEach(button=>button.addEventListener("click",()=>{
  document.querySelectorAll("[data-tab]").forEach(x=>x.classList.toggle("active",x===button));
  document.querySelectorAll(".view").forEach(x=>{if(x.id.startsWith("view-")) x.hidden=true;});
  $("view-"+button.dataset.tab).hidden=false;
  if(button.dataset.tab==="leaderboard") loadRanking();
}));
document.querySelectorAll("[data-faction]").forEach(button=>button.addEventListener("click",async()=>{
  try { const d=await api("/api/faction",{method:"POST",body:JSON.stringify({faction:button.dataset.faction})}); player=d.player; renderPlayer(); alert("Фракция выбрана: "+player.faction); }
  catch(e){alert(e.message);}
}));
document.querySelectorAll("[data-mission]").forEach(button=>button.addEventListener("click",async()=>{
  try { const d=await api("/api/mission",{method:"POST",body:JSON.stringify({key:button.dataset.mission})}); player=d.player; renderPlayer(); button.textContent="ГОТОВО"; button.disabled=true; }
  catch(e){alert(e.message);}
}));
async function loadRanking(){
  try { const d=await api("/api/leaderboard"); $("ranking").innerHTML=d.players.map((p,i)=>`<div class="rankrow"><span>${i+1}. ${escapeHtml(p.first_name||p.username||"PLAYER")} · ${escapeHtml(p.faction)}</span><b>${p.xp} XP</b></div>`).join("") || "Пока нет игроков."; }
  catch(e){$("ranking").textContent=e.message;}
}
function escapeHtml(value){return String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
async function loadAdmin(){
  try { const d=await api("/api/admin"); $("adminStats").textContent=`Игроков: ${d.players} · Кодовых приглашений: ${d.invites.length}`; }
  catch(e){$("adminStats").textContent=e.message;}
}
$("makeInvite").addEventListener("click",async()=>{
  try { const d=await api("/api/admin/invite",{method:"POST",body:JSON.stringify({code:$("newCode").value,uses:10})}); $("adminStats").textContent=`Создан код ${d.code} · использований: ${d.uses}`; $("newCode").value=""; }
  catch(e){alert(e.message);}
});
boot();
