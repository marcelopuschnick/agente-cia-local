"""
transcription_extractor.py
Cliente para Ollama — extrai mapa_de_montagem de uma transcricao Whisper.
"""
import json, os, requests
from dotenv import load_dotenv

load_dotenv()
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
MODEL       = os.getenv("OLLAMA_MODEL", "mistral:latest")


def chat(messages, temperature=0.3, max_tokens=2000):
    try:
        resp = requests.post(
            f"{OLLAMA_HOST}/api/chat",
            json={"model": MODEL, "messages": messages,
                  "options": {"temperature": temperature, "num_predict": max_tokens, "top_p": 0.8},
                  "stream": False},
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["message"]["content"], True
    except Exception as e:
        return f"[ERRO] {e}", False


def _prompt_sistema():
    return "\n".join([
        "Voce e editor de video. Analisa transcricao para extrair cortes de podcast ou entrevista.",
        "",
        "REGRAS:",
        "1. TIPOS: corte | insert | overlay | texto",
        "2. Cada corte PRECISA: inicio, fim, descricao, tipo, speaker, principal",
        "3. principal: true/false (APENAS UM true, o mais impactante)",
        "4. Speakers: entrevistador | entrevistado | geral",
        "5. Total entre 3-15 cortes. Responda APENAS em JSON puro.",
        "",
        'EXEMPLO: {"titulo":"Ep","duracao_total":300,"cortes":',
        '[{"inicio":8,"fim":18,"descricao":"Hook","tipo":"corte","speaker":"entrevistado","principal":true}]}',
    ])


def normalizar_mapa_tracks(mapa, meta=None):
    """Atribui tracks compatíveis com Resolve."""
    fontes_roll  = []
    fontes_close = []
    fontes_broll = []

    if meta and isinstance(meta, dict):
        for f in meta.get("fontes", []):
            t = (f.get("tipo", "") + " " + f.get("nota", "")).lower()
            a = f.get("arquivo", "")
            if any(k in t for k in ("roll", "principal", "main", "wide")):
                fontes_roll.append(a)
            elif any(k in t for k in ("close", "reacao", "cutaway", "face")):
                fontes_close.append(a)
            elif any(k in t for k in ("b-roll", "broll")):
                fontes_broll.append(a)

    if not fontes_roll:  fontes_roll  = ["main.mp4"]
    if not fontes_close: fontes_close = ["close.mp4"]
    if not fontes_broll: fontes_broll = ["broll.mp4"]

    for c in mapa.get("cortes", []):
        tipo = c.get("tipo", "corte")
        desc = c.get("descricao", "").lower()
        if tipo == "corte":
            c.setdefault("track", "V1")
            c.setdefault("fonte", fontes_roll[0])
        elif tipo == "insert":
            c.setdefault("track", "V3")
            if any(k in desc for k in ("broll", "b-roll", "externo", "imagem")):
                c.setdefault("fonte", fontes_broll[0])
            else:
                c.setdefault("fonte", fontes_close[0])
        elif tipo == "overlay":
            c.setdefault("track", "V4")
            c.setdefault("fonte", "OVERLAY")
        elif tipo == "texto":
            c.setdefault("track", "V5")
            c.setdefault("fonte", "LEGENDA")
        else:
            c.setdefault("track", "V1")
            c.setdefault("fonte", fontes_roll[0])
    return mapa


def extrair_mapa_montagem(transcricao_json_path, meta=None):
    try:
        with open(transcricao_json_path, "r", encoding="utf-8") as f:
            dados = json.load(f)
    except Exception as e:
        return {"erro": f"Falha ao carregar JSON: {e}"}

    segments = dados.get("segments", [])
    if not segments:
        return {"erro": "Nenhum segmento encontrado"}

    linhas = []
    for i, seg in enumerate(segments, 1):
        t0, t1 = seg.get("start", 0), seg.get("end", 0)
        linhas.append(f"[{i}] {t0:.1f}s - {t1:.1f}s | {seg.get('text','').strip()}")
    dur = segments[-1].get("end", 0)

    resposta, ok = chat([
        {"role": "system", "content": _prompt_sistema()},
        {"role": "user",   "content": f"Transcricao ({len(segments)} segs, {dur:.0f}s):\n\n{chr(10).join(linhas)}"},
    ], temperature=0.4, max_tokens=2500)

    if not ok:
        return {"erro": resposta}

    try:
        texto = resposta.strip()
        if "```json" in texto:
            texto = texto.split("```json")[1].split("```")[0].strip()
        elif "```" in texto:
            texto = texto.split("```")[1].split("```")[0].strip()
        mapa = json.loads(texto)
        if "cortes" not in mapa:
            return {"erro": "JSON sem 'cortes'", "raw": texto}

        mapa = normalizar_mapa_tracks(mapa, meta)
        mapa["source_file"] = transcricao_json_path
        return mapa
    except Exception as e:
        return {"erro": f"Falha ao parsear: {e}", "raw": resposta[:500]}
