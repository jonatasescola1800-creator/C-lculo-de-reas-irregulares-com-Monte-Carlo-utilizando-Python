import os
import io
import base64

import cv2
import numpy as np
from matplotlib.figure import Figure

PASTA = os.path.dirname(os.path.abspath(__file__))
IMAGEM_PADRAO = os.path.join(PASTA, "static", "mapa-brasil.webp")
MAX_LADO = 2400
COR_MASCARA_BGRA = (255, 124, 43, 255)  # azul


def png_base64(dados):
    return "data:image/png;base64," + base64.b64encode(dados).decode("utf-8")


class Mascara:
    def __init__(self):
        self.imagem = None
        self.imagem_hsv = None
        self.versao = 0
        self.tolerancia_h = 10
        self.tolerancia_sv = 40
        self.limite_historico = 25

        if os.path.exists(IMAGEM_PADRAO):
            img = cv2.imread(IMAGEM_PADRAO)
            if img is not None:
                self.definir_imagem(img)

    # ---------- imagem ----------
    def tem_imagem(self):
        return self.imagem is not None

    def definir_imagem(self, img):
        altura, largura = img.shape[:2]
        maior = max(altura, largura)
        if maior > MAX_LADO:
            f = MAX_LADO / maior
            img = cv2.resize(
                img, (int(largura * f), int(altura * f)), interpolation=cv2.INTER_AREA
            )

        self.imagem = img
        self.imagem_hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        self.versao += 1
        self.limpar()

    def carregar_bytes(self, dados):
        arr = np.frombuffer(dados, np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Arquivo de imagem inválido.")
        self.definir_imagem(img)

    def imagem_png(self):
        ok, buf = cv2.imencode(".png", self.imagem)
        return buf.tobytes()

    def limpar(self):
        forma = self.imagem_hsv.shape[:2]
        self.cores = []
        self.mascara_cores = np.zeros(forma, dtype=np.uint8)
        self.adicao = np.zeros(forma, dtype=np.uint8)
        self.remocao = np.zeros(forma, dtype=np.uint8)
        self.mascara_total = np.zeros(forma, dtype=np.uint8)
        self.historico = []
        self.pilha_refazer = []

    # ---------- estado ----------
    def estado(self):
        if not self.tem_imagem():
            return {"tem_imagem": False}

        altura, largura = self.mascara_total.shape
        return {
            "tem_imagem": True,
            "versao": self.versao,
            "largura": largura,
            "altura": altura,
            "tolerancia_h": self.tolerancia_h,
            "tolerancia_sv": self.tolerancia_sv,
            "pixels": int(np.count_nonzero(self.mascara_total == 255)),
            "total": int(largura * altura),
            "mascara": self.overlay_base64(),
        }

    def overlay_base64(self):
        altura, largura = self.mascara_total.shape
        rgba = np.zeros((altura, largura, 4), dtype=np.uint8)
        rgba[self.mascara_total == 255] = COR_MASCARA_BGRA
        ok, buf = cv2.imencode(".png", rgba)
        return png_base64(buf.tobytes())

    def mascara_png(self):
        ok, buf = cv2.imencode(".png", self.mascara_total)
        return buf.tobytes()

    def sobreposicao_png(self):
        base = self.imagem.copy()
        m = self.mascara_total == 255
        cor = np.array(COR_MASCARA_BGRA[:3], dtype=np.float32)
        base[m] = (0.5 * base[m].astype(np.float32) + 0.5 * cor).astype(np.uint8)
        contornos, _ = cv2.findContours(
            self.mascara_total, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        cv2.drawContours(base, contornos, -1, (255, 255, 255), 1)
        ok, buf = cv2.imencode(".png", base)
        return buf.tobytes()

    def tem_mascara(self):
        return bool(np.any(self.mascara_total == 255))

    # ---------- histórico ----------
    def _instantaneo(self):
        return (list(self.cores), self.adicao.copy(), self.remocao.copy())

    def _restaurar(self, estado):
        self.cores, self.adicao, self.remocao = estado
        self.recalcular()

    def salvar_estado(self):
        self.historico.append(self._instantaneo())
        if len(self.historico) > self.limite_historico:
            self.historico.pop(0)
        self.pilha_refazer = []

    def desfazer(self):
        if not self.tem_imagem() or not self.historico:
            return
        self.pilha_refazer.append(self._instantaneo())
        self._restaurar(self.historico.pop())

    def refazer(self):
        if not self.tem_imagem() or not self.pilha_refazer:
            return
        self.historico.append(self._instantaneo())
        self._restaurar(self.pilha_refazer.pop())

    def resetar(self):
        if not self.tem_imagem():
            return
        if self.cores or self.adicao.any() or self.remocao.any():
            self.salvar_estado()

        forma = self.imagem_hsv.shape[:2]
        self.cores = []
        self.adicao = np.zeros(forma, dtype=np.uint8)
        self.remocao = np.zeros(forma, dtype=np.uint8)
        self.recalcular()

    # ---------- máscara ----------
    def intervalo_cor(self, cor):
        h, s, v = cor
        inferior = np.array([
            max(0, h - self.tolerancia_h),
            max(0, s - self.tolerancia_sv),
            max(0, v - self.tolerancia_sv),
        ], dtype=np.uint8)
        superior = np.array([
            min(180, h + self.tolerancia_h),
            min(255, s + self.tolerancia_sv),
            min(255, v + self.tolerancia_sv),
        ], dtype=np.uint8)
        return cv2.inRange(self.imagem_hsv, inferior, superior)

    def combinar(self):
        base = cv2.bitwise_and(self.mascara_cores, cv2.bitwise_not(self.remocao))
        self.mascara_total = cv2.bitwise_or(base, self.adicao)

    def recalcular(self):
        self.mascara_cores = np.zeros(self.imagem_hsv.shape[:2], dtype=np.uint8)
        for cor in self.cores:
            self.mascara_cores = cv2.bitwise_or(
                self.mascara_cores, self.intervalo_cor(cor)
            )
        self.combinar()

    def fixar(self, nova):
        """Substitui toda a máscara por 'nova' (descarta cores e remoções)."""
        forma = self.imagem_hsv.shape[:2]
        self.cores = []
        self.adicao = nova.astype(np.uint8).copy()
        self.remocao = np.zeros(forma, dtype=np.uint8)
        self.recalcular()

    def definir_tolerancia(self, h, sv):
        self.tolerancia_h = max(0, min(90, h))
        self.tolerancia_sv = max(0, min(255, sv))
        self.recalcular()

    def adicionar_cor(self, x, y, contiguo=False):
        altura, largura = self.imagem_hsv.shape[:2]
        if x < 0 or x >= largura or y < 0 or y >= altura:
            return

        self.salvar_estado()
        cor = tuple(int(v) for v in self.imagem_hsv[y, x])

        if contiguo:
            faixa = self.intervalo_cor(cor)
            _, rotulos = cv2.connectedComponents(faixa, connectivity=8)
            rotulo = rotulos[y, x]
            if rotulo > 0:
                regiao = rotulos == rotulo
                self.adicao[regiao] = 255
                self.remocao[regiao] = 0
        else:
            self.cores.append(cor)

        self.recalcular()

    def _aplicar_traco(self, traco, pintar):
        alvo, outro = (self.adicao, self.remocao) if pintar else (self.remocao, self.adicao)
        alvo[traco > 0] = 255
        outro[traco > 0] = 0
        self.combinar()

    def pincel(self, pontos, raio, pintar):
        if not pontos:
            return

        self.salvar_estado()

        traco = np.zeros(self.imagem_hsv.shape[:2], dtype=np.uint8)
        espessura = max(1, 2 * raio)

        for i, (x, y) in enumerate(pontos):
            cv2.circle(traco, (x, y), raio, 255, -1)
            if i > 0:
                cv2.line(traco, pontos[i - 1], (x, y), 255, espessura)

        self._aplicar_traco(traco, pintar)

    def poligono(self, pontos, pintar):
        if len(pontos) < 3:
            return

        self.salvar_estado()

        traco = np.zeros(self.imagem_hsv.shape[:2], dtype=np.uint8)
        cv2.fillPoly(traco, [np.array(pontos, dtype=np.int32)], 255)
        self._aplicar_traco(traco, pintar)

    def operacao(self, acao, raio=3, area_min=50):
        m = self.mascara_total.copy()

        if acao == "inverter":
            nova = cv2.bitwise_not(m)

        elif acao == "preencher":
            h, w = m.shape
            pad = cv2.copyMakeBorder(m, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
            fundo = pad.copy()
            aux = np.zeros((h + 4, w + 4), dtype=np.uint8)
            cv2.floodFill(fundo, aux, (0, 0), 255)
            buracos = cv2.bitwise_not(fundo)[1:-1, 1:-1]
            nova = cv2.bitwise_or(m, buracos)

        elif acao == "suavizar":
            nova = cv2.medianBlur(m, 2 * raio + 1)

        elif acao in ("expandir", "contrair"):
            nucleo = cv2.getStructuringElement(
                cv2.MORPH_ELLIPSE, (2 * raio + 1, 2 * raio + 1)
            )
            nova = cv2.dilate(m, nucleo) if acao == "expandir" else cv2.erode(m, nucleo)

        elif acao == "ruido":
            _, rotulos, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
            manter = stats[:, cv2.CC_STAT_AREA] >= area_min
            manter[0] = False
            nova = np.where(manter[rotulos], 255, 0).astype(np.uint8)

        else:
            raise ValueError("Operação desconhecida.")

        self.salvar_estado()
        self.fixar(nova)

    def importar_mascara_bytes(self, dados):
        img = cv2.imdecode(np.frombuffer(dados, np.uint8), cv2.IMREAD_UNCHANGED)
        if img is None:
            raise ValueError("Arquivo de máscara inválido.")

        if img.ndim == 3 and img.shape[2] == 4:
            alfa = img[:, :, 3]
            base = alfa if alfa.min() < 255 else cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY)
        elif img.ndim == 3:
            base = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        else:
            base = img

        if base.dtype != np.uint8:
            base = cv2.normalize(base, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)

        altura, largura = self.mascara_total.shape
        if base.shape != (altura, largura):
            base = cv2.resize(base, (largura, altura), interpolation=cv2.INTER_NEAREST)

        nova = np.where(base > 127, 255, 0).astype(np.uint8)
        self.salvar_estado()
        self.fixar(nova)

    # ---------- escala ----------
    @staticmethod
    def calcular_escala(pontos, distancia_real):
        (x1, y1), (x2, y2) = pontos
        distancia_pixels = np.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)

        if distancia_pixels == 0:
            raise ValueError("Os dois pontos de escala são iguais.")

        unidade_por_pixel = distancia_real / distancia_pixels
        return unidade_por_pixel ** 2

    # ---------- monte carlo ----------
    def simular_monte_carlo(self, n, escala, rng, com_pontos=False):
        altura, largura = self.mascara_total.shape

        x = rng.integers(0, largura, n, dtype=np.int32)
        y = rng.integers(0, altura, n, dtype=np.int32)

        dentro = self.mascara_total[y, x] == 255
        k = int(np.count_nonzero(dentro))

        area_total = largura * altura * escala
        area = (k / n) * area_total

        if com_pontos:
            return area, x[dentro], y[dentro], x[~dentro], y[~dentro]
        return area, None, None, None, None

    @staticmethod
    def figura_base64(fig, dpi=100):
        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight", dpi=dpi)
        return png_base64(buf.getvalue())

    def grafico_pontos(self, n, xd, yd, xf, yf, rng, limite=12000):
        def amostra(x, y):
            if len(x) > limite:
                idx = rng.choice(len(x), limite, replace=False)
                return x[idx], y[idx]
            return x, y

        xd, yd = amostra(xd, yd)
        xf, yf = amostra(xf, yf)

        fig = Figure(figsize=(5, 5))
        ax = fig.subplots()
        ax.imshow(cv2.cvtColor(self.imagem, cv2.COLOR_BGR2RGB), alpha=0.35)
        ax.scatter(xd, yd, color="#2b7cff", s=2, label="Dentro")
        ax.scatter(xf, yf, color="#ff4d4f", s=2, label="Fora")
        ax.set_title(f"Monte Carlo (N = {n:,})".replace(",", "."))
        ax.legend(loc="upper right", markerscale=4)
        ax.axis("off")
        return self.figura_base64(fig, dpi=90)

    def grafico_convergencia(self, simulacoes, erros):
        fig = Figure(figsize=(7, 3.8))
        ax = fig.subplots()
        ax.plot(simulacoes, erros, marker="o", color="#2b7cff", label="Erro obtido")

        if erros and erros[0] > 0:
            ref = [erros[0] * np.sqrt(simulacoes[0] / n) for n in simulacoes]
            ax.plot(simulacoes, ref, "--", color="#888888", label="Referência 1/√N")

        ax.set_xscale("log")
        if erros and min(erros) > 0:
            ax.set_yscale("log")
        ax.set_xlabel("Número de simulações")
        ax.set_ylabel("Erro percentual (%)")
        ax.set_title("Convergência do Método de Monte Carlo")
        ax.grid(True, alpha=0.3, which="both")
        ax.legend()
        return self.figura_base64(fig)

    def simular(self, escala, etapas=5, repeticoes=1, semente=None, l=10):
        # escala = área de 1 pixel na unidade escolhida (ex.: km²/pixel)
        pixels = int(np.count_nonzero(self.mascara_total == 255))
        area_real = pixels * escala

        if area_real == 0:
            raise ValueError("A máscara está vazia.")

        altura, largura = self.mascara_total.shape
        area_total = largura * altura * escala
        rng = np.random.default_rng(semente)

        resultados, simulacoes, erros = [], [], []

        for i in range(etapas):
            n = 100 * l ** (i + 1)
            areas = []
            grafico = None

            for r in range(repeticoes):
                area, xd, yd, xf, yf = self.simular_monte_carlo(
                    n, escala, rng, com_pontos=(r == 0)
                )
                areas.append(area)
                if r == 0:
                    grafico = self.grafico_pontos(n, xd, yd, xf, yf, rng)
                    del xd, yd, xf, yf

            areas = np.array(areas)
            area_mc = float(areas.mean())
            erro_abs = float(np.mean(np.abs(areas - area_real)))
            erro_pct = erro_abs / area_real * 100
            desvio = float(areas.std(ddof=1)) if repeticoes > 1 else None

            p = min(max(area_mc / area_total, 0.0), 1.0)
            margem = 1.96 * np.sqrt(p * (1 - p) / n) * area_total

            simulacoes.append(n)
            erros.append(erro_pct)

            resultados.append({
                "indice": i + 1,
                "n": n,
                "area_monte_carlo": round(area_mc, 3),
                "margem_95": round(float(margem), 3),
                "desvio": round(desvio, 3) if desvio is not None else None,
                "area_real": round(float(area_real), 3),
                "erro_absoluto": round(erro_abs, 3),
                "erro_percentual": round(float(erro_pct), 3),
                "grafico": grafico,
            })

        return {
            "area_real": round(float(area_real), 3),
            "pixels": pixels,
            "repeticoes": repeticoes,
            "resultados": resultados,
            "convergencia": self.grafico_convergencia(simulacoes, erros),
        }