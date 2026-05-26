# Agente de IA Local — Assistente de Roteirização e Conteúdo

Sistema de assistência para roteirização, validação e organização de conteúdo institucional. Roda 100% off-line, sem envio de dados para APIs externas — adequado para ambientes com restrições de sigilo e conformidade LGPD.

## Como funciona

1. **Entrada**: transcrição de reunião, entrevista ou brainstorm (texto puro)
2. **Processamento**: modelo local via Ollama (Hermes) ou LM Studio (Qwen)
3. **Saída**: roteiro estruturado, resumo executivo, validação de clareza

## Módulos

- **Roteirização**: transforma brainstorming em roteiro de vídeo institucional
- **Validação**: verifica clareza, tom institucional e adequação ao público
- **Organização**: exporta para formato Notion, Markdown ou EDL (DaVinci Resolve)

## Uso rápido

```bash
# Roteirização
python roteirizador.py transcricao.txt --tom institucional

# Validação
python validador.py roteiro.json --score-minimo 75
```

## Por que local

- Conteúdo corporativo sensível nunca sai da máquina
- Sem fila de API, sem rate limit
- Custo zero — nenhuma dependência de provedores pagos
- Funciona em rede isolada (air-gapped)

## Stack

- Python 3.10+
- Ollama (modelos locais)
- LM Studio (alternativa local)
- Pydantic (validação de schemas)
- Markdown + EDL export
