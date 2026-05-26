#!/usr/bin/env python3
"""
orchestrator.py
Orquestrador de pipeline de edição com IA local.
Recebe transcrições (Whisper) ou mapas prontos, extrai cortes via LLM local,
valida por segundo LLM, e exporta para formatos de edição (EDL, OTIO).

Modos:
  python orchestrator.py --processar /path/transcricao.json
  python orchestrator.py --watch
  python orchestrator.py --batch
  python orchestrator.py --cron

Fluxo por arquivo:
  1. Recebe transcricao.json ou mapa_montagem.json
  2. Se mapa nao existe: LLM local extrai mapa_montagem da transcricao
  3. Segundo LLM local valida o mapa (score 0-100)
  4. Classifica em APROVADO / APROVADO_REVISAR / REJEITADO
  5. Exporta EDL + OTIO para aprovados
  6. Gera relatorio TXT
"""
import os, sys, json, argparse, time, shutil
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# Clientes locais (arquivos deste repo)
import transcription_extractor as extractor
import validator as validator
import export_mapper as export_mapper

load_dotenv()

# === CONFIGS ===
SCORE_APROVAR = int(os.getenv("SCORE_APROVAR", "70"))
SCORE_REJEITAR = int(os.getenv("SCORE_REJEITAR", "40"))
FPS = int(os.getenv("FPS", "25"))

BASE = Path(__file__).parent.resolve()
DIRS = {
    "inputs": BASE / "inputs",
    "output": BASE / "output",
    "approved": BASE / "approved",
    "rejected": BASE / "rejected",
    "logs": BASE / "logs",
}


def exportar_mapa(mapa: dict, prefixo: str, pasta: Path) -> dict:
    """Exporta mapa_montagem pra EDL + OTIO. Retorna dict com caminhos."""
    try:
        return export_mapper.exportar(mapa, prefixo, pasta, fps=FPS)
    except Exception as e:
        return {"erro": str(e)}


def segundos_para_tc(seg, fps=FPS):
    """segundos -> HH:MM:SS:FF"""
    h = int(seg // 3600)
    m = int((seg % 3600) // 60)
    s = int(seg % 60)
    f = int((seg - int(seg)) * fps)
    return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"


def setup_dirs():
    for d in DIRS.values():
        d.mkdir(exist_ok=True)


def escrever_log(nome: str, texto: str):
    caminho = DIRS["logs"] / f"{nome}_{datetime.now().strftime('%Y%m%d_%H%M')}.txt"
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(texto)
    return caminho


def carregar_transcricao(caminho: Path) -> dict:
    """Carrega JSON Whisper {"segments": [...]} ou mapa {"cortes": [...]}."""
    with open(caminho, "r", encoding="utf-8") as f:
        dados = json.load(f)
    if "cortes" in dados:
        return {"tipo": "mapa", "dados": dados}
    if "segments" in dados:
        return {"tipo": "transcricao", "dados": dados}
    return {"tipo": "desconhecido", "dados": dados}


def processar_arquivo(caminho: Path, modo_cron=False) -> dict:
    """Processa um arquivo e retorna dict com resultado."""
    nome = caminho.stem
    if not modo_cron:
        print(f"\n{'='*50}")
        print(f"[PROCESSAR] {nome}")
        print("="*50)

    resultado = {
        "arquivo": str(caminho), "nome": nome, "status": "ERRO",
        "score": 0, "qtd_cortes": 0, "duracao": 0.0,
        "issues": [], "sugestoes": [],
        "mapa_path": "", "relatorio_path": "",
    }

    # PASSO 1: Carregar
    try:
        entrada = carregar_transcricao(caminho)
    except Exception as e:
        resultado["issues"].append(f"Falha ao carregar arquivo: {e}")
        return resultado

    mapa = None

    # PASSO 2: Se mapa pronto, usa direto
    if entrada["tipo"] == "mapa":
        mapa = entrada["dados"]
        if not modo_cron:
            print(f"  [INFO] Mapa pronto: {len(mapa.get('cortes', []))} cortes.")

    # PASSO 3: Se transcrição, extrai com LLM
    elif entrada["tipo"] == "transcricao":
        if not modo_cron:
            print("  [INFO] LLM extraindo mapa_montagem...")
        mapa = extractor.extrair_mapa_montagem(str(caminho))
        if "erro" in mapa:
            resultado["issues"].append(f"Extracao falhou: {mapa['erro']}")
            return resultado
        mapa_path = DIRS["output"] / f"{nome}_mapa_montagem.json"
        with open(mapa_path, "w", encoding="utf-8") as f:
            json.dump(mapa, f, indent=2, ensure_ascii=False)
        resultado["mapa_path"] = str(mapa_path)
        if not modo_cron:
            print(f"  [OK] Mapa salvo: {mapa_path}")
    else:
        resultado["issues"].append(f"Tipo desconhecido: {entrada['tipo']}")
        return resultado

    # PASSO 4: Validar com segundo LLM
    if not modo_cron:
        print("  [INFO] Validando mapa...")
    validacao = validator.validar_mapa_montagem(mapa)
    resultado["score"] = validacao.get("score", 0)
    resultado["issues"] = validacao.get("issues", [])
    resultado["sugestoes"] = validacao.get("sugestoes", [])

    score = resultado["score"]
    aprovado = validacao.get("aprovado", False)

    # PASSO 5: Decisão
    if aprovado and score >= SCORE_APROVAR:
        status = "APROVADO"
        destino = DIRS["approved"]
    elif score >= SCORE_REJEITAR:
        status = "APROVADO_REVISAR"
        destino = DIRS["approved"]
    else:
        status = "REJEITADO"
        destino = DIRS["rejected"]

    resultado["status"] = status
    resultado["qtd_cortes"] = len(mapa.get("cortes", []))
    resultado["duracao"] = mapa.get("duracao_total", 0.0)

    # Salva mapa no destino
    destino_mapa = destino / f"{nome}_mapa_montagem.json"
    with open(destino_mapa, "w", encoding="utf-8") as f:
        json.dump(mapa, f, indent=2, ensure_ascii=False)

    # Salva validacao
    val_path = destino / f"{nome}_validacao.json"
    with open(val_path, "w", encoding="utf-8") as f:
        json.dump(validacao, f, indent=2, ensure_ascii=False)

    # PASSO 6: Relatorio
    relatorio = gerar_relatorio_txt(nome, mapa, validacao, status)
    relatorio_path = destino / f"{nome}_relatorio.txt"
    with open(relatorio_path, "w", encoding="utf-8") as f:
        f.write(relatorio)
    resultado["relatorio_path"] = str(relatorio_path)

    # PASSO 7: Exporta EDL + OTIO (aprovados)
    if "APROVADO" in status:
        exports = exportar_mapa(mapa, nome, destino)
        resultado["exports"] = exports
        if not modo_cron:
            for k, v in exports.items():
                if v:
                    print(f"  -> export [{k}]: {v}")

    if not modo_cron:
        print(f"  [{'OK' if 'APROVADO' in status else 'REV'}] {status} | Score: {score} | Cortes: {resultado['qtd_cortes']}")
        print(f"  -> {destino_mapa}")
        print(f"  -> {relatorio_path}")

    return resultado


def gerar_relatorio_txt(nome, mapa, validacao, status):
    """Gera relatorio simples em TXT puro."""
    linhas = []
    linhas.append("=" * 50)
    linhas.append(f"RELATORIO: {nome}")
    linhas.append(f"Gerado: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    linhas.append(f"Status: {status}")
    linhas.append(f"Score: {validacao.get('score', 0)}/100")
    linhas.append("=" * 50)

    if validacao.get("issues"):
        linhas.append("\n[ISSUES]")
        for i in validacao["issues"]:
            linhas.append(f"  - {i}")

    if validacao.get("sugestoes"):
        linhas.append("\n[SUGESTOES]")
        for i in validacao["sugestoes"]:
            linhas.append(f"  - {i}")

    linhas.append("\n[MAPA DE MONTAGEM]")
    linhas.append(f"Titulo: {mapa.get('titulo', 'N/A')}")
    linhas.append(f"Duracao total: {mapa.get('duracao_total', 0):.1f}s")
    linhas.append(f"Cortes: {len(mapa.get('cortes', []))}")
    linhas.append("")

    for i, c in enumerate(mapa.get("cortes", []), 1):
        t0 = segundos_para_tc(c.get("inicio", 0))
        t1 = segundos_para_tc(c.get("fim", 0))
        dur = c.get("fim", 0) - c.get("inicio", 0)
        linhas.append(f"  Corte {i:02d} | {t0} -> {t1} ({dur:.1f}s)")
        linhas.append(f"  Tipo: {c.get('tipo', '?')} | Speaker: {c.get('speaker', '?')}")
        linhas.append(f"  Desc: {c.get('descricao', 'N/A')}")
        linhas.append("")

    linhas.append("\n[PROXIMOS PASSOS]")
    if "APROVADO" in status:
        linhas.append("  1. Abra o DaVinci Resolve")
        linhas.append("  2. Importe o vídeo base na Track V1")
        linhas.append("  3. Use o mapa_montagem.json para marcar os cortes")
        linhas.append("  4. V3 inserts com cobertura")
        linhas.append("  5. Aplique overlay texto (V4/V5)")
    else:
        linhas.append("  - REVISAR MANUALMENTE antes da edicao")
        linhas.append(f"  - Veja validacao JSON para detalhes")

    linhas.append("\n" + "=" * 50)
    return "\n".join(linhas)


def gerar_relatorio_geral(resultados: list, modo_cron=False) -> str:
    """Relatorio geral da execucao."""
    aprovados = [r for r in resultados if "APROVADO" in r.get("status", "")]
    rejeitados = [r for r in resultados if "REJEITADO" in r.get("status", "")]
    erros = [r for r in resultados if r.get("status", "") == "ERRO"]

    linhas = []
    linhas.append("=" * 55)
    linhas.append("RELATORIO — PIPELINE LOCAL DE EDICAO")
    linhas.append(f"Data: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    linhas.append("=" * 55)
    linhas.append(f"\nProcessados: {len(resultados)}")
    linhas.append(f"Aprovados:   {len(aprovados)}")
    linhas.append(f"Rejeitados:  {len(rejeitados)}")
    linhas.append(f"Erros:       {len(erros)}")
    linhas.append("")

    if aprovados and not modo_cron:
        linhas.append("[APROVADOS] — Prontos para edicao:")
        for r in aprovados:
            linhas.append(f"  ✓ {r['nome']} | score {r['score']} | {r['qtd_cortes']} cortes | {r['duracao']:.0f}s")
        linhas.append("")

    if rejeitados:
        linhas.append("[REJEITADOS] — Precisam revisao:")
        for r in rejeitados:
            linhas.append(f"  ⚠ {r['nome']} | score {r['score']} | issues: {len(r['issues'])}")
        linhas.append("")

    if erros:
        linhas.append("[ERROS]:")
        for r in erros:
            linhas.append(f"  ✗ {r['nome']}: {', '.join(r.get('issues', ['?']))}")
        linhas.append("")

    linhas.append("=" * 55)
    linhas.append(f"Diretorios:  Aprovados: {DIRS['approved']} | Rejeitados: {DIRS['rejected']} | Logs: {DIRS['logs']}")
    return "\n".join(linhas)


def scan_entradas() -> list:
    exts = ("*.json", "*.JSON")
    arquivos = []
    for ext in exts:
        arquivos.extend(DIRS["inputs"].glob(ext))
    return sorted(arquivos)


def mover_processado(origem: Path):
    destino = DIRS["output"] / origem.name
    if destino.exists():
        destino = DIRS["output"] / f"{origem.stem}_{datetime.now().strftime('%H%M')}{origem.suffix}"
    shutil.move(str(origem), str(destino))
    return destino


def run_manual(arquivo):
    caminho = Path(arquivo).resolve()
    if not caminho.exists():
        print(f"Erro: arquivo nao encontrado: {caminho}")
        sys.exit(1)
    if caminho.parent != DIRS["inputs"]:
        dest = DIRS["inputs"] / caminho.name
        shutil.copy2(str(caminho), str(dest))
        caminho = dest
    resultado = processar_arquivo(caminho)
    mover_processado(caminho)
    print("\n" + "="*55 + "\n" + gerar_relatorio_geral([resultado]))


def run_batch(cron=False):
    arquivos = scan_entradas()
    if not arquivos:
        msg = "[BATCH] Nenhum arquivo em inputs/ para processar."
        print(msg)
        if cron:
            escrever_log("batch_vazio", msg)
        return
    if not cron:
        print(f"[BATCH] {len(arquivos)} arquivo(s)...")
    resultados = []
    for arq in arquivos:
        resultado = processar_arquivo(arq, modo_cron=cron)
        resultados.append(resultado)
        mover_processado(arq)
        time.sleep(1)
    relatorio = gerar_relatorio_geral(resultados, modo_cron=cron)
    log_path = DIRS["logs"] / f"relatorio_{datetime.now().strftime('%Y%m%d_%H%M')}.txt"
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(relatorio)
    if cron:
        aprov = len([r for r in resultados if "APROVADO" in r.get("status", "")])
        print(f"[CRON] Concluido: {len(resultados)} arq. Aprovados: {aprov}. Log: {log_path}")
    else:
        print("\n" + relatorio)


def run_watch():
    try:
        from watchdog.observers import Observer
        from watchdog.events import FileSystemEventHandler
    except ImportError:
        print("watchdog nao instalado: pip install watchdog")
        sys.exit(1)

    class Handler(FileSystemEventHandler):
        def on_created(self, event):
            if event.is_directory:
                return
            if event.src_path.endswith((".json", ".JSON")):
                print(f"[WATCH] Novo: {event.src_path}")
                time.sleep(2)
                resultado = processar_arquivo(Path(event.src_path))
                mover_processado(Path(event.src_path))
                print("\n" + gerar_relatorio_geral([resultado]))

    observer = Observer()
    observer.schedule(Handler(), str(DIRS["inputs"]), recursive=False)
    observer.start()
    print(f"[WATCH] Monitorando {DIRS['inputs']}/ — Ctrl+C para parar.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
    print("Encerrado.")


# === MAIN ===
def main():
    setup_dirs()
    parser = argparse.ArgumentParser(description="Pipeline local de edicao com IA")
    parser.add_argument("--processar", metavar="FILE", help="Processa um JSON especifico")
    parser.add_argument("--watch", action="store_true", help="Monitora inputs/")
    parser.add_argument("--batch", action="store_true", help="Processa tudo em inputs/")
    parser.add_argument("--cron", action="store_true", help="Modo silencioso")
    parser.add_argument("--limpar", action="store_true", help="Limpa approved/ e rejected/")
    args = parser.parse_args()

    if args.limpar:
        if input("Apaga tudo em approved/ e rejected/. Continuar? (s/N): ").lower() == "s":
            for d in [DIRS["approved"], DIRS["rejected"], DIRS["output"]]:
                for f in d.iterdir():
                    f.unlink()
            print("Limpo.")
        return

    if args.processar:
        run_manual(args.processar)
    elif args.watch:
        run_watch()
    elif args.batch or args.cron:
        run_batch(cron=args.cron)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
