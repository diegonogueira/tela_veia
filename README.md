# app — gerador de vídeos de review de filmes (estilo "Tela Véia")

Você passa o nome de um filme e o app: pesquisa **informações reais** (TMDb + IMDb/OMDb +
Wikipédia), escreve um **roteiro** de review aprofundado em PT-BR, **narra** com voz natural,
monta um **vídeo 16:9** com estética retrô, gera uma **thumbnail** chamativa e os
**metadados do YouTube** — pronto pra você subir.

> **Princípio**: nunca inventar. O LLM só escreve a partir do dossiê de fatos coletado das
> fontes, e um segundo passo de verificação remove/suaviza o que não tiver respaldo.

## Instalação

```bash
cd ~/projects/tela_véia
python -m venv .venv && source .venv/bin/activate
pip install -r app/requirements.txt          # requests, Pillow, PyYAML
sudo pacman -S ffmpeg                         # se ainda não tiver

cp app/.env.example app/.env                  # preencha as chaves (têm plano grátis)
```

### Chaves necessárias (todas com free tier)
- `TMDB_API_KEY` — themoviedb.org/settings/api (dados do filme)
- `OMDB_API_KEY` — omdbapi.com/apikey.aspx (notas IMDb/RT/Metacritic)
- `AZURE_SPEECH_KEY` + `AZURE_SPEECH_REGION` — portal.azure.com (narração neural)
- Imagem IA: Pollinations é grátis e não precisa de chave.

**Roteiro (LLM) — sem chave por padrão:** o default `llm.provider: claude-cli` usa o
**Claude Code com a sua assinatura** (ex.: Claude Max) via `claude -p`, então **não precisa
de `ANTHROPIC_API_KEY`** nem paga por token — basta estar logado no Claude Code (`claude`
no PATH). Se preferir a API paga, troque para `provider: anthropic` e preencha
`ANTHROPIC_API_KEY` (console.anthropic.com, ~centavos/vídeo).

## Uso

```bash
python app/app.py "Cidade de Deus" --year 2002
python app/app.py "Matrix"
python app/app.py "Duna" --only thumbnail              # roda só um estágio
```

Saída em `output/<slug>/`: `video.mp4`, `thumb.jpg`, `youtube.txt`, `legendas.srt`,
`facts.json`, `roteiro_final.json`, `factcheck_report.json`, `credits.json`.

## Trocar modelos (tudo plugável)

Edite `app/config.yaml` ou use flags:

```bash
python app/app.py "Akira" --llm anthropic:claude-opus-4-8     # roteiro com Opus
python app/app.py "Akira" --tts azure:pt-BR-AntonioNeural     # outra voz
python app/app.py "Akira" --tts coqui --image none            # TTS local, sem arte IA
python app/app.py "Akira" --intensity 0.3                     # menos "tela véia"
```

| Categoria | Default | Alternativas |
|---|---|---|
| LLM | `claude-cli:claude-sonnet-4-6` (assinatura) | `claude-cli:claude-opus-4-8`, `anthropic:claude-sonnet-4-6` (API paga), `openai:gpt-4o`, `ollama:llama3.1` |
| TTS | `azure:pt-BR-ThalitaNeural` | `azure:pt-BR-AntonioNeural`, `openai`, `coqui`, `piper` |
| Imagem | `pollinations` | `openai-image`, `none` |

## Estágios do pipeline (com cache/resumo)
`resolve → gather → script → factcheck → tts → subtitles → visuals → assemble → thumbnail → metadata`

Cada estágio salva em `output/<slug>/` e é pulado se já existir. Para refazer um estágio,
apague o arquivo correspondente (ou a pasta `output/<slug>/` inteira) e rode de novo.

## Créditos e direitos
- Tudo que é usado entra na **tela de créditos** (fim do vídeo) **e** na descrição:
  TMDb, OMDb/IMDb, Wikipédia (CC BY-SA), música e os modelos de IA usados.
- Não embutimos trechos do filme (evita Content ID); usamos imagens oficiais + arte IA.
- Música: coloque trilhas royalty-free em `app/assets/music/` (veja o README de lá).

## Notas
- Voz "natural": toda TTS é IA, mas as vozes neurais da Azure são bem naturais. Para soar
  como **você**, use `tts: coqui` com `speaker_wav` (clonagem local e gratuita).
- Filmes obscuros têm menos fontes → o app fala menos, em vez de inventar. É proposital.
