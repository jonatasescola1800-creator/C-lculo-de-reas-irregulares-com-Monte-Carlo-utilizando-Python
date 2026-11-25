from flask import Flask, jsonify, render_template, request, send_file, Response
import io

from mascara import Mascara

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024
mascara = Mascara()


def erro(msg, codigo=400):
    return jsonify({"erro": msg}), codigo


def exige_imagem():
    if not mascara.tem_imagem():
        return erro("Nenhuma imagem carregada.")
    return None


@app.errorhandler(413)
def arquivo_grande(e):
    return erro("Arquivo muito grande (máx. 30 MB).", 413)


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


@app.route("/desfazer", methods=["POST"])
def desfazer():
    mascara.desfazer()
    return jsonify(mascara.estado())


@app.route("/resetar", methods=["POST"])
def resetar():
    mascara.resetar()
    return jsonify(mascara.estado())


@app.errorhandler(Exception)
def erro_geral(e):
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return jsonify({"erro": e.description}), e.code
    import traceback
    traceback.print_exc()
    return jsonify({"erro": f"Erro interno: {e}"}), 500


@app.route("/simular", methods=["POST"])
def simular():
    if (r := exige_imagem()):
        return r
    d = request.get_json() or {}

    if d.get("mascara"):
        try:
            mascara.definir_mascara_dataurl(d["mascara"])
        except Exception as e:
            return erro(f"Máscara inválida: {e}")

    try:
        pontos = [(int(p[0]), int(p[1])) for p in d["pontos"]]
        distancia_km = float(d["distancia_km"])
        etapas = max(1, min(5, int(d.get("etapas", 5))))
    except (KeyError, TypeError, ValueError, IndexError):
        return erro("Dados inválidos.")

    if len(pontos) != 2:
        return erro("Selecione dois pontos de escala.")
    if distancia_km <= 0:
        return erro("A distância real deve ser maior que zero.")
    if not mascara.tem_mascara():
        return erro("A máscara está vazia no servidor. Pinte a máscara de novo.")

    try:
        return jsonify(mascara.simular(pontos, distancia_km, etapas))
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


if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)