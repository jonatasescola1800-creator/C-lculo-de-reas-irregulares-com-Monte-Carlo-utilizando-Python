const $ = id => document.getElementById(id);

const imagem = $("imagem");
const sobreposicao = $("sobreposicao");
const guias = $("guias");
const palco = $("palco");
const visor = $("visor");
const vazio = $("vazio");
const statusEl = $("status");
const resultados = $("resultados");

const inputArquivo = $("arquivo");
const inputDistancia = $("distancia");
const inputTamanho = $("tamanho");
const inputOpacidade = $("opacidade");
const inputTolH = $("tol-h");
const inputTolSV = $("tol-sv");
const chkMascara = $("chk-mascara");
const chkContiguo = $("contiguo");
const btnSimular = $("btn-simular");

const MENSAGENS = {
    cor: "Cor: clique na imagem para adicionar cores semelhantes à máscara.",
    pincel: "Pincel: arraste para pintar a máscara.",
    borracha: "Borracha: arraste para apagar da máscara.",
    escala: "Escala: clique em dois pontos com distância real conhecida."
};

let modo = "cor";
let pontos = [];
let raio = parseInt(inputTamanho.value);
let cursor = null;
let desenhando = false;
let traco = [];
let zoom = 1;
let pixels = 0;
let totalPx = 0;
let ultimo = null;
let espaco = false;
let pan = null;
let ignorarClique = false;
let temImagem = false;

const ehPincel = () => modo === "pincel" || modo === "borracha";
const fmt = (v, d = 3) => Number(v).toLocaleString("pt-BR", { maximumFractionDigits: d });

// ---------- utilidades ----------
function aviso(texto, tipo = "") {
    const el = document.createElement("div");
    el.className = "aviso " + tipo;
    el.textContent = texto;
    $("avisos").appendChild(el);
    setTimeout(() => el.remove(), 3500);
}

async function enviar(url, dados) {
    const r = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(dados || {})
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.erro || "Erro no servidor.");
    return j;
}

function comAviso(promessa) {
    return promessa.catch(e => aviso(e.message, "erro"));
}

// ---------- estado / máscara ----------
function aplicarEstado(e) {
    if (!e || !e.tem_imagem) return;
    sobreposicao.src = e.mascara;
    pixels = e.pixels;
    totalPx = e.total;
    atualizarInfo();
}

function kmPorPixel() {
    const d = parseFloat(inputDistancia.value);
    if (pontos.length !== 2 || !d || d <= 0) return null;
    const dist = Math.hypot(pontos[1].x - pontos[0].x, pontos[1].y - pontos[0].y);
    return dist > 0 ? d / dist : null;
}

function atualizarInfo() {
    const pct = totalPx ? (pixels / totalPx) * 100 : 0;
    $("info-mascara").textContent = `${pixels.toLocaleString("pt-BR")} px (${pct.toFixed(2)}%)`;
    $("info-escala").textContent = `${pontos.length}/2`;

    const k = kmPorPixel();
    $("info-area").textContent = k ? fmt(pixels * k * k, 2) + " km²" : "—";
}

// ---------- imagem / zoom ----------
function carregarImagem(versao) {
    return new Promise(resolve => {
        imagem.onload = () => {
            vazio.hidden = true;
            palco.hidden = false;
            temImagem = true;
            ajustar();
            resolve();
        };
        imagem.src = "/imagem?v=" + versao;
    });
}

function aplicarZoom(novo, ancora) {
    if (!temImagem) return;
    const antes = zoom;
    zoom = Math.max(0.1, Math.min(8, novo));

    const rect = visor.getBoundingClientRect();
    const ax = ancora ? ancora.x - rect.left : visor.clientWidth / 2;
    const ay = ancora ? ancora.y - rect.top : visor.clientHeight / 2;
    const cx = (visor.scrollLeft + ax) / antes;
    const cy = (visor.scrollTop + ay) / antes;

    palco.style.width = imagem.naturalWidth * zoom + "px";
    visor.scrollLeft = cx * zoom - ax;
    visor.scrollTop = cy * zoom - ay;

    $("zoom-valor").textContent = Math.round(zoom * 100) + "%";
    desenhar();
}

function ajustar() {
    if (!temImagem) return;
    const f = Math.min(
        (visor.clientWidth - 24) / imagem.naturalWidth,
        (visor.clientHeight - 24) / imagem.naturalHeight,
        3
    );
    zoom = f;
    palco.style.width = imagem.naturalWidth * zoom + "px";
    $("zoom-valor").textContent = Math.round(zoom * 100) + "%";
    visor.scrollLeft = 0;
    visor.scrollTop = 0;
    desenhar();
}

function posicao(evento) {
    const rect = imagem.getBoundingClientRect();
    const x = Math.floor((evento.clientX - rect.left) * imagem.naturalWidth / rect.width);
    const y = Math.floor((evento.clientY - rect.top) * imagem.naturalHeight / rect.height);
    return {
        x: Math.max(0, Math.min(imagem.naturalWidth - 1, x)),
        y: Math.max(0, Math.min(imagem.naturalHeight - 1, y))
    };
}

// ---------- desenho das guias ----------
function desenhar() {
    if (!temImagem) return;

    guias.width = imagem.clientWidth;
    guias.height = imagem.clientHeight;
    const ctx = guias.getContext("2d");
    ctx.clearRect(0, 0, guias.width, guias.height);

    const f = imagem.clientWidth / imagem.naturalWidth;

    if (desenhando && traco.length > 0) {
        ctx.save();
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.lineWidth = Math.max(1, 2 * raio * f);
        ctx.strokeStyle = modo === "pincel" ? "rgba(0,150,255,.45)" : "rgba(255,0,0,.45)";
        ctx.beginPath();
        ctx.moveTo(traco[0].x * f, traco[0].y * f);
        traco.forEach(p => ctx.lineTo(p.x * f, p.y * f));
        if (traco.length === 1) ctx.lineTo(traco[0].x * f + 0.01, traco[0].y * f);
        ctx.stroke();
        ctx.restore();
    }

    if (pontos.length === 2) {
        ctx.strokeStyle = "#ffd400";
        ctx.lineWidth = 2;
        ctx.setLineDash([6, 4]);
        ctx.beginPath();
        ctx.moveTo(pontos[0].x * f, pontos[0].y * f);
        ctx.lineTo(pontos[1].x * f, pontos[1].y * f);
        ctx.stroke();
        ctx.setLineDash([]);
    }

    pontos.forEach((p, i) => {
        ctx.fillStyle = "#22c55e";
        ctx.strokeStyle = "#fff";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(p.x * f, p.y * f, 7, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#fff";
        ctx.font = "bold 10px sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(String(i + 1), p.x * f, p.y * f + 0.5);
    });

    if (ehPincel() && cursor && !espaco) {
        const r = Math.max(1, raio * f);
        ctx.lineWidth = 3;
        ctx.strokeStyle = "#000";
        ctx.beginPath();
        ctx.arc(cursor.x * f, cursor.y * f, r, 0, Math.PI * 2);
        ctx.stroke();
        ctx.lineWidth = 1;
        ctx.strokeStyle = "#fff";
        ctx.beginPath();
        ctx.arc(cursor.x * f, cursor.y * f, r, 0, Math.PI * 2);
        ctx.stroke();
    }
}

function atualizarCursor() {
    if (espaco) palco.style.cursor = pan ? "grabbing" : "grab";
    else palco.style.cursor = ehPincel() ? "none" : "crosshair";
}

// ---------- modos ----------
function definirModo(novo) {
    modo = novo;
    document.querySelectorAll(".ferramenta").forEach(b => {
        b.classList.toggle("ativo", b.dataset.modo === modo);
    });
    statusEl.textContent = MENSAGENS[modo] + "  (Espaço + arrastar = mover · Ctrl + scroll = zoom · botão direito = desfazer)";
    atualizarCursor();
    desenhar();
}

document.querySelectorAll(".ferramenta").forEach(b => {
    b.addEventListener("click", () => definirModo(b.dataset.modo));
});

// ---------- interação com o palco ----------
palco.addEventListener("mousedown", e => {
    if (e.button === 1 || (e.button === 0 && espaco)) {
        e.preventDefault();
        pan = { x: e.clientX, y: e.clientY, sl: visor.scrollLeft, st: visor.scrollTop };
        atualizarCursor();
        return;
    }

    if (!ehPincel() || e.button !== 0) return;

    e.preventDefault();
    desenhando = true;
    traco = [posicao(e)];
    desenhar();
});

palco.addEventListener("mousemove", e => {
    if (pan) return;
    cursor = posicao(e);

    if (desenhando) {
        const ultimoP = traco[traco.length - 1];
        if (!ultimoP || ultimoP.x !== cursor.x || ultimoP.y !== cursor.y) traco.push(cursor);
    }
    desenhar();
});

palco.addEventListener("mouseleave", () => {
    cursor = null;
    desenhar();
});

window.addEventListener("mousemove", e => {
    if (!pan) return;
    visor.scrollLeft = pan.sl - (e.clientX - pan.x);
    visor.scrollTop = pan.st - (e.clientY - pan.y);
    ignorarClique = true;
});

window.addEventListener("mouseup", () => {
    if (pan) {
        pan = null;
        atualizarCursor();
        setTimeout(() => (ignorarClique = false), 0);
        return;
    }

    if (!desenhando) return;

    desenhando = false;
    const pts = traco.map(p => [p.x, p.y]);
    const acao = modo === "pincel" ? "pintar" : "apagar";
    traco = [];
    desenhar();

    comAviso(enviar("/pincel", { pontos: pts, raio, acao }).then(aplicarEstado));
});

palco.addEventListener("click", e => {
    if (ignorarClique || espaco) return;
    const { x, y } = posicao(e);

    if (modo === "cor") {
        comAviso(enviar("/cor", { x, y, contiguo: chkContiguo.checked }).then(aplicarEstado));
    } else if (modo === "escala") {
        if (pontos.length >= 2) {
            aviso("Já existem dois pontos. Use o botão direito para remover.");
            return;
        }
        pontos.push({ x, y });
        desenhar();
        atualizarInfo();
        if (pontos.length === 2) aviso("Escala definida. Informe a distância real em km.", "ok");
    }
});

palco.addEventListener("contextmenu", e => {
    e.preventDefault();
    desfazer();
});

visor.addEventListener("wheel", e => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    aplicarZoom(zoom * (e.deltaY < 0 ? 1.15 : 1 / 1.15), { x: e.clientX, y: e.clientY });
}, { passive: false });

// ---------- ações ----------
function desfazer() {
    if (modo === "escala") {
        if (pontos.length > 0) {
            pontos.pop();
            desenhar();
            atualizarInfo();
        }
    } else if (temImagem) {
        comAviso(enviar("/desfazer").then(aplicarEstado));
    }
}

$("btn-desfazer").addEventListener("click", desfazer);

$("btn-resetar").addEventListener("click", () => {
    if (!temImagem) return;
    comAviso(enviar("/resetar").then(aplicarEstado));
});

$("btn-reset-escala").addEventListener("click", () => {
    pontos = [];
    desenhar();
    atualizarInfo();
});

$("zoom-mais").addEventListener("click", () => aplicarZoom(zoom * 1.25));
$("zoom-menos").addEventListener("click", () => aplicarZoom(zoom / 1.25));
$("zoom-ajustar").addEventListener("click", ajustar);

$("btn-exportar").addEventListener("click", () => {
    if (!temImagem) return aviso("Carregue uma imagem primeiro.", "erro");
    window.location = "/exportar";
});

// ---------- sliders ----------
inputTamanho.addEventListener("input", () => {
    raio = parseInt(inputTamanho.value);
    $("tamanho-valor").textContent = raio;
    desenhar();
});

function aplicarOpacidade() {
    $("opacidade-valor").textContent = inputOpacidade.value;
    sobreposicao.style.opacity = chkMascara.checked ? inputOpacidade.value / 100 : 0;
}
inputOpacidade.addEventListener("input", aplicarOpacidade);
chkMascara.addEventListener("change", aplicarOpacidade);

let temporizador = null;
function enviarTolerancia() {
    $("tol-h-valor").textContent = inputTolH.value;
    $("tol-sv-valor").textContent = inputTolSV.value;
    if (!temImagem) return;

    clearTimeout(temporizador);
    temporizador = setTimeout(() => {
        comAviso(enviar("/tolerancia", {
            h: parseInt(inputTolH.value),
            sv: parseInt(inputTolSV.value)
        }).then(aplicarEstado));
    }, 150);
}
inputTolH.addEventListener("input", enviarTolerancia);
inputTolSV.addEventListener("input", enviarTolerancia);

inputDistancia.addEventListener("input", atualizarInfo);

// ---------- upload ----------
async function enviarArquivo(arquivo) {
    if (!arquivo) return;
    if (!arquivo.type.startsWith("image/")) {
        return aviso("Selecione um arquivo de imagem.", "erro");
    }

    const form = new FormData();
    form.append("arquivo", arquivo);

    try {
        const r = await fetch("/upload", { method: "POST", body: form });
        const e = await r.json();
        if (!r.ok) throw new Error(e.erro || "Falha no upload.");

        pontos = [];
        ultimo = null;
        resultados.hidden = true;
        resultados.innerHTML = "";

        await carregarImagem(e.versao);
        aplicarEstado(e);
        aviso(`Imagem carregada (${e.largura}×${e.altura}).`, "ok");
    } catch (err) {
        aviso(err.message, "erro");
    }
}

$("btn-abrir").addEventListener("click", () => inputArquivo.click());
vazio.addEventListener("click", () => inputArquivo.click());
inputArquivo.addEventListener("change", () => {
    enviarArquivo(inputArquivo.files[0]);
    inputArquivo.value = "";
});

["dragenter", "dragover"].forEach(ev =>
    visor.addEventListener(ev, e => {
        e.preventDefault();
        visor.classList.add("arrastando");
    })
);
["dragleave", "drop"].forEach(ev =>
    visor.addEventListener(ev, e => {
        e.preventDefault();
        visor.classList.remove("arrastando");
    })
);
visor.addEventListener("drop", e => enviarArquivo(e.dataTransfer.files[0]));

window.addEventListener("paste", e => {
    const item = [...(e.clipboardData?.items || [])].find(i => i.type.startsWith("image/"));
    if (item) enviarArquivo(item.getAsFile());
});

// ---------- atalhos ----------
function emCampo(e) {
    const t = e.target;
    return t.tagName === "TEXTAREA" || (t.tagName === "INPUT" && ["number", "text"].includes(t.type)) || t.tagName === "SELECT";
}

window.addEventListener("keydown", e => {
    if (emCampo(e)) return;

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        desfazer();
        return;
    }

    if (e.code === "Space") {
        e.preventDefault();
        if (!espaco) {
            espaco = true;
            atualizarCursor();
            desenhar();
        }
        return;
    }

    if (e.ctrlKey || e.metaKey || e.altKey) return;

    const k = e.key.toLowerCase();
    if (k === "c") definirModo("cor");
    else if (k === "b") definirModo("pincel");
    else if (k === "e") definirModo("borracha");
    else if (k === "s") definirModo("escala");
    else if (k === "[" || k === "]") {
        const novo = Math.max(1, Math.min(150, raio + (k === "]" ? 5 : -5)));
        inputTamanho.value = novo;
        inputTamanho.dispatchEvent(new Event("input"));
    } else if (k === "+" || k === "=") aplicarZoom(zoom * 1.25);
    else if (k === "-") aplicarZoom(zoom / 1.25);
    else if (k === "0") ajustar();
});

window.addEventListener("keyup", e => {
    if (e.code === "Space") {
        espaco = false;
        atualizarCursor();
    }
});

window.addEventListener("resize", desenhar);

// ---------- simulação ----------
btnSimular.addEventListener("click", async () => {
    if (!temImagem) return aviso("Carregue uma imagem primeiro.", "erro");
    if (pontos.length !== 2) return aviso("Defina os dois pontos de escala.", "erro");

    const distancia = parseFloat(inputDistancia.value);
    if (!distancia || distancia <= 0) return aviso("Informe uma distância real válida (km).", "erro");
    if (pixels === 0) return aviso("A máscara está vazia.", "erro");

    btnSimular.disabled = true;
    btnSimular.textContent = "⏳ Simulando...";

    try {
        const d = await enviar("/simular", {
            pontos: pontos.map(p => [p.x, p.y]),
            distancia_km: distancia,
            etapas: parseInt($("etapas").value),
            mascara: sobreposicao.src.startsWith("data:") ? sobreposicao.src : null
        });
        ultimo = d;
        mostrarResultados(d);
        aviso("Simulação concluída.", "ok");
        resultados.scrollIntoView({ behavior: "smooth" });
    } catch (e) {
        aviso(e.message, "erro");
    } finally {
        btnSimular.disabled = false;
        btnSimular.textContent = "▶ Simular";
    }
});

function mostrarResultados(d) {
    const melhor = d.resultados[d.resultados.length - 1];

    const linhas = d.resultados.map(r => `
        <tr>
            <td>${r.n.toLocaleString("pt-BR")}</td>
            <td>${fmt(r.area_monte_carlo)}</td>
            <td>± ${fmt(r.margem_95)}</td>
            <td>${fmt(r.erro_absoluto)}</td>
            <td class="${r.erro_percentual < 1 ? "bom" : ""}">${fmt(r.erro_percentual)}%</td>
        </tr>`).join("");

    const grade = d.resultados.map(r => `
        <div class="cartao">
            <img src="${r.grafico}" alt="Simulação ${r.indice}">
        </div>`).join("");

    resultados.innerHTML = `
        <h2>Resultados</h2>

        <div class="resumo">
            <div class="metrica"><small>Área real (por pixel)</small><b>${fmt(d.area_real)} km²</b></div>
            <div class="metrica"><small>Melhor estimativa (N = ${melhor.n.toLocaleString("pt-BR")})</small><b>${fmt(melhor.area_monte_carlo)} km²</b></div>
            <div class="metrica"><small>Erro da melhor estimativa</small><b>${fmt(melhor.erro_percentual)}%</b></div>
            <div class="metrica"><small>Pixels na máscara</small><b>${d.pixels.toLocaleString("pt-BR")}</b></div>
        </div>

        <div class="tabela-wrap">
            <table>
                <thead>
                    <tr>
                        <th>N</th>
                        <th>Área MC (km²)</th>
                        <th>Margem 95%</th>
                        <th>Erro absoluto</th>
                        <th>Erro %</th>
                    </tr>
                </thead>
                <tbody>${linhas}</tbody>
            </table>
        </div>

        <div class="acoes-resultado">
            <button class="btn" id="btn-csv">⬇️ Baixar CSV</button>
        </div>

        <h2>Convergência</h2>
        <div class="cartao conv"><img src="${d.convergencia}" alt="Convergência"></div>

        <h2>Simulações</h2>
        <div class="grade">${grade}</div>
    `;

    resultados.hidden = false;
    $("btn-csv").addEventListener("click", baixarCSV);
}

function baixarCSV() {
    if (!ultimo) return;

    const linhas = [["n", "area_monte_carlo_km2", "margem_95_km2", "area_real_km2", "erro_absoluto", "erro_percentual"]];
    ultimo.resultados.forEach(r => {
        linhas.push([r.n, r.area_monte_carlo, r.margem_95, r.area_real, r.erro_absoluto, r.erro_percentual]);
    });

    const csv = "\ufeff" + linhas.map(l => l.join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "resultados_monte_carlo.csv";
    a.click();
    URL.revokeObjectURL(a.href);
}

// ---------- lightbox ----------
resultados.addEventListener("click", e => {
    if (e.target.tagName !== "IMG") return;
    const lb = $("lightbox");
    lb.querySelector("img").src = e.target.src;
    lb.hidden = false;
});
$("lightbox").addEventListener("click", () => ($("lightbox").hidden = true));
window.addEventListener("keydown", e => {
    if (e.key === "Escape") $("lightbox").hidden = true;
});

// ---------- início ----------
(async function iniciar() {
    aplicarOpacidade();
    definirModo("cor");

    try {
        const e = await (await fetch("/estado")).json();
        if (e.tem_imagem) {
            inputTolH.value = e.tolerancia_h;
            inputTolSV.value = e.tolerancia_sv;
            $("tol-h-valor").textContent = e.tolerancia_h;
            $("tol-sv-valor").textContent = e.tolerancia_sv;
            await carregarImagem(e.versao);
            aplicarEstado(e);
        }
    } catch (err) {
        console.error(err);
    }
})();