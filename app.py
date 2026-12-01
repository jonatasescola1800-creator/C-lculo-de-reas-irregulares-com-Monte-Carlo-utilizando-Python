import io
import base64
import traceback

import cv2
import numpy as np
from flask import Flask, jsonify, render_template, request, send_file, Response
from werkzeug.exceptions import HTTPException

import mascara as modulo_mascara
from mascara import Mascara

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024
mascara = Mascara()

print("mascara.py carregado de:", modulo_mascara.__file__)


def erro(msg, codigo=400):
    return jsonify({"erro": msg}), codigo


def exige_imagem():
    if not mascara.tem_imagem():
        return erro("Nenhuma imagem carregada.")
    return None


def aplicar_mascara_dataurl(url):
    """Sincroniza a máscara do servidor com o PNG (data URL) enviado pelo navegador."""
    dados = base64.b64decode(url.split(",", 1)[1])
    img = cv2.imdecode(np.frombuffer(dados, np.uint8), cv2.IMREAD_UNCHANGED)

    if img is None or img.ndim < 3 or img.shape[2] < 4:
        raise ValueError("formato inesperado")

    if img.shape[:2] != mascara.mascara_total.shape:
        raise ValueError("tamanho diferente da imagem carregada no servidor")

    nova = np.where(img[:, :, 3] > 0, 255, 0).astype(np.uint8)

    if not np.array_equal(nova, mascara.mascara_total):
        mascara.salvar_estado()
        mascara.fixar(nova)


@app.errorhandler(Exception)
def erro_geral(e):
    if isinstance(e, HTTPException):
        return jsonify({"erro": e.description}), e.code
    traceback.print_exc()
    return jsonify({"erro": f"Erro interno: {e}"}), 500


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/estado")
def estado():
    return jsonify(mascara.estado())


@app.route("/imagem")
def imagem():
    if not mascara.tem_imagem():
        return erro("Sem imagem.", 404)
    resp = Response(mascara.imagem_png(), mimetype="image/png")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/upload", methods=["POST"])
def upload():
    arquivo = request.files.get("arquivo")
    if not arquivo:
        return erro("Nenhum arquivo enviado.")
    try:
        mascara.carregar_bytes(arquivo.read())
    except ValueError as e:
        return erro(str(e))
    return jsonify(mascara.estado())


@app.route("/importar-mascara", methods=["POST"])
def importar_mascara():
    if (r := exige_imagem()):
        return r
    arquivo = request.files.get("arquivo")
    if not arquivo:
        return erro("Nenhum arquivo enviado.")
    try:
        mascara.importar_mascara_bytes(arquivo.read())
    except ValueError as e:
        return erro(str(e))
    return jsonify(mascara.estado())


@app.route("/cor", methods=["POST"])
def cor():
    if (r := exige_imagem()):
        return r
    d = request.get_json() or {}
    try:
        x, y = int(d["x"]), int(d["y"])
    except (KeyError, TypeError, ValueError):
        return erro("Dados inválidos.")
    mascara.adicionar_cor(x, y, bool(d.get("contiguo", False)))
    return jsonify(mascara.estado())


@app.route("/tolerancia", methods=["POST"])
def tolerancia():
    if (r := exige_imagem()):
        return r
    d = request.get_json() or {}
    try:
        mascara.definir_tolerancia(int(d["h"]), int(d["sv"]))
    except (KeyError, TypeError, ValueError):
        return erro("Dados inválidos.")
    return jsonify(mascara.estado())


@app.route("/pincel", methods=["POST"])
def pincel():
    if (r := exige_imagem()):
        return r
    d = request.get_json() or {}
    try:
        pontos = [(int(p[0]), int(p[1])) for p in d["pontos"]]
        raio = max(1, min(500, int(d["raio"])))
        pintar = d["acao"] == "pintar"
    except (KeyError, TypeError, ValueError, IndexError):
        return erro("Dados inválidos.")
    mascara.pincel(pontos, raio, pintar)
    return jsonify(mascara.estado())


@app.route("/poligono", methods=["POST"])
def poligono():
    if (r := exige_imagem()):
        return r
    d = request.get_json() or {}
    try:
        pontos = [(int(p[0]), int(p[1])) for p in d["pontos"]]
        pintar = d["acao"] == "pintar"
    except (KeyError, TypeError, ValueError, IndexError):
        return erro("Dados inválidos.")
    if len(pontos) < 3:
        return erro("O laço precisa de pelo menos 3 pontos.")
    mascara.poligono(pontos, pintar)
    return jsonify(mascara.estado())


@app.route("/operacao", methods=["POST"])
def operacao():
    if (r := exige_imagem()):
        return r
    d = request.get_json() or {}
    try:
        acao = str(d["acao"])
        raio = max(1, min(25, int(d.get("raio", 3))))
        area_min = max(0, int(d.get("area_min", 50)))
        mascara.operacao(acao, raio, area_min)
    except (KeyError, TypeError, ValueError) as e:
        return erro(str(e) or "Dados inválidos.")
    return jsonify(mascara.estado())


@app.route("/desfazer", methods=["POST"])
def desfazer():
    mascara.desfazer()
    return jsonify(mascara.estado())


@app.route("/refazer", methods=["POST"])
def refazer():
    mascara.refazer()
    return jsonify(mascara.estado())


@app.route("/resetar", methods=["POST"])
def resetar():
    mascara.resetar()
    return jsonify(mascara.estado())


@app.route("/simular", methods=["POST"])
def simular():
    if (r := exige_imagem()):
        return r
    d = request.get_json() or {}

    if d.get("mascara"):
        try:
            aplicar_mascara_dataurl(d["mascara"])
        except Exception as e:
            return erro(f"Máscara inválida: {e}")

    try:
        pontos = [(int(p[0]), int(p[1])) for p in d["pontos"]]
        distancia = float(d["distancia"])
        etapas = max(1, min(5, int(d.get("etapas", 5))))
        repeticoes = max(1, min(10, int(d.get("repeticoes", 1))))
        semente = d.get("semente")
        semente = int(semente) if semente not in (None, "") else None
    except (KeyError, TypeError, ValueError, IndexError):
        return erro("Dados inválidos.")

    if len(pontos) != 2:
        return erro("Selecione dois pontos de escala.")
    if distancia <= 0:
        return erro("A distância real deve ser maior que zero.")
    if not mascara.tem_mascara():
        return erro("A máscara está vazia no servidor. Pinte a máscara de novo.")

    try:
        return jsonify(mascara.simular(pontos, distancia, etapas, repeticoes, semente))
    except ValueError as e:
        return erro(str(e))


@app.route("/exportar")
def exportar():
    if not mascara.tem_imagem():
        return erro("Sem imagem.", 404)
    return send_file(
        io.BytesIO(mascara.mascara_png()),
        mimetype="image/png",
        as_attachment=True,
        download_name="mascara.png",
    )


@app.route("/exportar-sobreposicao")
def exportar_sobreposicao():
    if not mascara.tem_imagem():
        return erro("Sem imagem.", 404)
    return send_file(
        io.BytesIO(mascara.sobreposicao_png()),
        mimetype="image/png",
        as_attachment=True,
        download_name="sobreposicao.png",
    )


if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)