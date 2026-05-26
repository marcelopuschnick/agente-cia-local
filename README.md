# Agente de Edição Local

Pipeline completo de **edição assistida por IA rodando 100% local** — sem jamais tocar dados sensíveis na nuvem.

---

## O que faz

1. **Recebe** transcrição Whisper (JSON) ou mapa de montagem pronto
2. **Extrai cortes** com LLM local (Ollama) — identifica speakers, inserts, overlays
3. **Valida** com segundo LLM local — score 0-100, issues e sugestões
4. **Classifica** automaticamente: APROVADO / APROVADO_REVISAR / REJEITADO
5. **Exporta** para DaVinci Resolve via **EDL** e **OTIO** com múltiplas tracks

---

## Componentes

| Arquivo | Função |
|---------|--------|
| `orchestrator.py` | Orquestrador: extrai → valida → classifica → exporta. Watchdog, batch, cron |
| `transcription_extractor.py` | Extrai mapa de montagem de transcrição via Ollama |
| `validator.py` | Valida mapas de montagem (score + issues) via LLM local |
| `export_mapper.py` | Exporta mapas para EDL+OTIO multi-track (V1/V3/V4/V5) |

## Requisitos

- Python 3.11+
- Ollama ou LM Studio rodando localmente
- OpenTimelineIO (opcional, pip install opentimelineio)
- watchdog (opcional, para modo watch)

```bash
pip install -r requirements.txt
```

## Uso

```bash
# Modo manual: processar um arquivo específico
python orchestrator.py --processar entrevista.json

# Modo batch: processar tudo em inputs/
python orchestrator.py --batch

# Modo watchdog: monitora pasta em tempo real
python orchestrator.py --watch

# Modo cron: silencioso, pra agendamento nocturno
0 2 * * * cd /path/to/repo && python orchestrator.py --cron
```

## Arquitetura

```
inputs/
  entrevista.json          ← coloca aqui
output/
  entrevista_mapa.json     ← mapa gerado
approved/
  entrevista_mapa.json
  entrevista_V1.edl        ← EDL track V1 (Resolve)
  entrevista_V3.edl        ← EDL track V3
  entrevista_ALL.edl       ← EDL geral
  entrevista_MULTITRACK.otio ← OpenTimelineIO
  entrevista_relatorio.txt   ← relatório legível
rejected/                  ← mapas com score < limiar
logs/                      ← logs de todas as execuções
```

## Diferencial: LGPD por Design

- Dois LLMs rodando **em paralelo na máquina local**
- Nenhuma API externa — zero envio de transcrições/entrevistas para a nuvem
- EDL e OTIO são formatos abertos — sem vendor lock-in
- Metadata completa em cada clip: speaker, tipo, fonte, flag "principal"

## Exemplo de fluxo

```bash
# 1. Gerar transcricao Whisper offline
whisper input.mp4 --model large-v3 --output_format json

# 2. Colocar no pipeline
mv input.json repo/inputs/
python orchestrator.py --batch

# 3. Importar no Resolve
File → Import → Timeline from EDL…
```

---

**Stack:** Python, Ollama, OpenTimelineIO, EDL (CMX3600), YAML, watchdog
