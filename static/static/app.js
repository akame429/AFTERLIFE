
const tg = window.Telegram?.WebApp;

if (tg) {
    tg.ready();
    tg.expand();
}

const initData = tg?.initData || "";

let player = null;
let isOwner = false;

const headers = {
    "Content-Type": "application/json",
    "X-Telegram-Init-Data": initData
};

const $ = id => document.getElementById(id);

function message(text) {
    const el = $("message");
    if (el) el.textContent = text;
}

async function api(url, opts = {}) {
    const response = await fetch(url, {
        ...opts,
        headers: {
            ...headers,
            ...(opts.headers || {})
        }
    });

    const data = await response.json();

    if (!response.ok) {
        throw new Error(data.error || "Ошибка запроса");
    }

    return data;
}

function showApp(data) {
    player = data.player;
    isOwner = !!data.is_owner;

    $("gate").hidden = true;
    $("app").hidden = false;
    $("nav").hidden = false;

    renderPlayer();

    $("profileInfo").textContent =
        `ID: ${player.user_id} · @${player.username || "unknown"} · Фракция: ${player.faction}`;

    if (isOwner) {
        $("admin").hidden = false;
        loadAdmin();
    }
}

function renderPlayer() {
    const name =
        player.first_name ||
        player.username ||
        "PLAYER";

    $("playerName").textContent = name.toUpperCase();
    $("playerFaction").textContent =
        "FACTION: " + (player.faction || "NONE");

    $("level").textContent = player.level;
    $("xp").textContent = player.xp + " XP";
    $("coins").textContent = player.coins + " ◈";

    $("progress").style.width =
        Math.min(100, (player.xp / 500) * 100) + "%";
}

async function boot() {
    if (!tg) {
        message("Открой AFTERLIFE через Telegram.");
        return;
    }

    if (!initData) {
        message("Telegram не передал данные авторизации. Закрой приложение и открой его кнопкой бота.");
        return;
    }

    try {
        const data = await api("/api/me");
        showApp(data);
    } catch (error) {
        if (error.message.includes("приглашения")) {
            message("Введи код приглашения для входа.");
        } else {
            message(error.message);
        }
    }
}

$("enter").onclick = async () => {
    try {
        const data = await api("/api/enter", {
            method: "POST",
            body: JSON.stringify({
                invite: $("invite").value.trim()
            })
        });

        showApp(data);
    } catch (error) {
        message(error.message);
    }
};

document.querySelectorAll("[data-tab]").forEach(button => {
    button.onclick = () => {
        document.querySelectorAll("[data-tab]").forEach(item => {
            item.classList.toggle("active", item === button);
        });

        document.querySelectorAll(".view").forEach(view => {
            view.hidden = true;
        });

        $("view-" + button.dataset.tab).hidden = false;

        if (button.dataset.tab === "leaderboard") {
            loadRanking();
        }
    };
});

document.querySelectorAll("[data-faction]").forEach(button => {
    button.onclick = async () => {
        try {
            const data = await api("/api/faction", {
                method: "POST",
                body: JSON.stringify({
                    faction: button.dataset.faction
                })
            });

            player = data.player;
            renderPlayer();
        } catch (error) {
            alert(error.message);
        }
    };
});

document.querySelectorAll("[data-mission]").forEach(button => {
    button.onclick = async () => {
        try {
            const data = await api("/api/mission", {
                method: "POST",
                body: JSON.stringify({
                    key: button.dataset.mission
                })
            });

            player = data.player;
            renderPlayer();

            button.textContent = "ВЫПОЛНЕНО";
            button.disabled = true;
        } catch (error) {
            alert(error.message);
        }
    };
});

async function loadRanking() {
    try {
        const data = await api("/api/leaderboard");

        $("ranking").innerHTML =
            data.players.map((item, index) =>
                `<div class="rankrow">
                    <span>${index + 1}. ${item.first_name || item.username || "PLAYER"} · ${item.faction || ""}</span>
                    <b>${item.xp} XP</b>
                </div>`
            ).join("") || "Пока нет игроков";
    } catch (error) {
        $("ranking").textContent = error.message;
    }
}

async function loadAdmin() {
    try {
        const data = await api("/api/admin");

        $("adminStats").textContent =
            `Игроков: ${data.players} · Приглашений: ${data.invites.length}`;
    } catch (error) {
        $("adminStats").textContent = error.message;
    }
}

$("makeInvite").onclick = async () => {
    try {
        const data = await api("/api/admin/invite", {
            method: "POST",
            body: JSON.stringify({
                uses: 10
            })
        });

        $("adminStats").textContent =
            `Создан код ${data.code} · использований: ${data.uses}`;

        $("newCode").value = "";
    } catch (error) {
        alert(error.message);
    }
};

boot();
