"""
validator.py
Validador de mapa de montagem via LLM local (OpenAI-compatible API).
Manda o mapa_montagem.json para um modelo local e recebe score + issues + sugestoes.
"""
import os, json, requests
from dotenv import load_dotenv

load_dotenv()
LLM_URL = os.getenv("LLM_URL", "http://localhost:8080/v1")
MODEL   = os.getenv("LLM_MODEL", "mistral:latest")


def chat(messages, temperature=0.3, max_tokens=2000):
    try:
        resp = requests.post(
            f"{LLM_URL}/chat/completions",
            headers={"Content-Type": "application/json"},
            json={"model": MODEL, "messages": messages,
                  "temperature": temperature, "max_tokens": max_tokens, "top_p": 0.9},
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"], True
    except Exception as e:
        return f"[ERRO] {e}", False


def validar_mapa_montagem(mapa_json: dict) -> dict:
    """
    Valida um mapa de montagem JSON e retorna:
    {"aprovado": bool, "score": int, "issues": [str], "sugestoes": [str]}
    """
    payload = json.dumps(mapa_json, indent=2, ensure_ascii=False)
    prompt = (
        "Voce e um validador tecnico de edicao de video. "
        "Recebe um JSON de mapa de montagem e deve validar:\n"
        "1. Se todos os timecodes estao em ordem crescente\n"
        "2. Se cada corte tem inicio e fim validos (fim > inicio)\n"
        "3. Se os tipos de corte sao validos (corte, insert, overlay, texto)\n"
        "4. Se ha pelo menos um corte principal\n"
        "5. Se os speaker labels fazem sentido\n"
        "Responda APENAS em JSON puro:\n"
        '{"aprovado": true/false, "score": 0-100, "issues": ["msg"], "sugestoes": ["msg"]}'
    )

    resposta, ok = chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": f"Valide este mapa:\n{payload}"},
    ], temperature=0.1, max_tokens=1500)

    if not ok:
        return {"aprovado": False, "score": 0, "issues": [resposta], "sugestoes": ["Verificar conexao com LLM"]}

    try:
        texto = resposta.strip()
        if "```" in texto:
            for bl in texto.split("```"):
                bl = bl.strip()
                if bl.startswith("json"):
                    bl = bl[4:].strip()
                if bl.startswith("{"):
                    return json.loads(bl)
        return json.loads(texto)
    except json.JSONDecodeError:
        return {"aprovado": False, "score": 10, "issues": [resposta[:200]], "sugestoes": ["Tentar novamente"], "raw": resposta}
