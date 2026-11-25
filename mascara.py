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

    def tem_mascara(self):
        return bool(np.any(self.mascara_total == 255))

    def definir_mascara_dataurl(self, url):
        dados = base64.b64decode(url.split(",", 1)[1])
        img = cv2.imdecode(np.frombuffer(dados, np.uint8), cv2.IMREAD_UNCHANGED)

        if img is None or img.ndim < 3 or img.shape[2] < 4:
            raise ValueError("formato inesperado")
        if img.shape[:2] != self.mascara_total.shape:
            raise ValueError("tamanho diferente da imagem carregada no servidor")

        self.mascara_total = np.where(img[:, :, 3] > 0, 255, 0).astype(np.uint8)

    # ---------- histórico ----------
    def salvar_estado(self):
        self.historico.append(
            (list(self.cores), self.adicao.copy(), self.remocao.copy())
        )
        if len(self.historico) > self.limite_historico:
            self.historico.pop(0)

    def desfazer(self):
        if not self.tem_imagem() or not self.historico:
            return
        self.cores, self.adicao, self.remocao = self.historico.pop()
        self.recalcular()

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

        alvo, outro = (self.adicao, self.remocao) if pintar else (self.remocao, self.adicao)
        alvo[traco > 0] = 255
        outro[traco > 0] = 0

        self.combinar()

    # ---------- escala ----------
    @staticmethod
    def calcular_escala(pontos, distancia_real_km):
        (x1, y1), (x2, y2) = pontos
        distancia_pixels = np.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)

        if distancia_pixels == 0:
            raise ValueError("Os dois pontos de escala são iguais.")

        km_por_pixel = distancia_real_km / distancia_pixels
        return km_por_pixel ** 2

    # ---------- monte carlo ----------
    def simular_monte_carlo(self, n, escala_km2):
        altura, largura = self.mascara_total.shape

        x = np.random.randint(0, largura, n, dtype=np.int32)
        y = np.random.randint(0, altura, n, dtype=np.int32)

        dentro = self.mascara_total[y, x] == 255
        k = int(np.count_nonzero(dentro))

        area_total_km2 = largura * altura * escala_km2
        p = k / n
        area_km2 = p * area_total_km2
        margem_km2 = 1.96 * np.sqrt(p * (1 - p) / n) * area_total_km2

        return area_km2, margem_km2, x[dentro], y[dentro], x[~dentro], y[~dentro]

    @staticmethod
    def figura_base64(fig, dpi=100):
        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight", dpi=dpi)
        return png_base64(buf.getvalue())

    def grafico_pontos(self, n, xd, yd, xf, yf, limite=12000):
        def amostra(x, y):
            if len(x) > limite:
                idx = np.random.choice(len(x), limite, replace=False)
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
        fig = Figure(figsize=(7, 3.6))
        ax = fig.subplots()
        ax.plot(simulacoes, erros, marker="o", color="#2b7cff")
        ax.set_xscale("log")
        ax.set_xlabel("Número de simulações")
        ax.set_ylabel("Erro percentual (%)")
        ax.set_title("Convergência do Método de Monte Carlo")
        ax.grid(True, alpha=0.3)
        return self.figura_base64(fig)

    def simular(self, pontos, distancia_km, etapas=5, l=10):
        escala_km2 = self.calcular_escala(pontos, distancia_km)
        pixels = int(np.count_nonzero(self.mascara_total == 255))
        area_real = pixels * escala_km2

        if area_real == 0:
            raise ValueError("A máscara está vazia.")

        resultados, simulacoes, erros = [], [], []

        for i in range(etapas):
            n = 100 * l ** (i + 1)

            area_mc, margem, xd, yd, xf, yf = self.simular_monte_carlo(n, escala_km2)

            erro_abs = abs(area_mc - area_real)
            erro_pct = erro_abs / area_real * 100

            simulacoes.append(n)
            erros.append(erro_pct)

            resultados.append({
                "indice": i + 1,
                "n": n,
                "area_monte_carlo": round(float(area_mc), 3),
                "margem_95": round(float(margem), 3),
                "area_real": round(float(area_real), 3),
                "erro_absoluto": round(float(erro_abs), 3),
                "erro_percentual": round(float(erro_pct), 3),
                "grafico": self.grafico_pontos(n, xd, yd, xf, yf),
            })

        return {
            "area_real": round(float(area_real), 3),
            "pixels": pixels,
            "resultados": resultados,
            "convergencia": self.grafico_convergencia(simulacoes, erros),
        }