# 🎄 Árvore de Natal 3D em ASCII

Animação de uma árvore de Natal 3D renderizada como arte ASCII colorida, feita em
**Python + pygame + numpy**. Roda no desktop e também **no navegador** (WebAssembly via
[pygbag](https://pygame-web.github.io/)).

Sequência: chão de neve → árvore crescendo → festão em espiral → bolas uma a uma →
presentes → estrela brilhando → mensagem "Feliz Natal!".

## Rodar localmente (desktop)

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py                   # opções: --velocidade 1.5  --enfeites 35
```

Teclas: **R** reinicia · **ESC** sai.

## Rodar no navegador (local)

```bash
pip install -r requirements-build.txt
pygbag main.py                   # abre em http://localhost:8000
```

Para só gerar os arquivos estáticos: `pygbag --build .` → saída em `build/web/`.

## Deploy na Render

A raiz do repositório tem um [`render.yaml`](../render.yaml) (Blueprint) que publica o jogo como **Static Site**:

1. Envie o projeto para o GitHub.
2. Na Render: **New → Blueprint** e selecione o repositório.
   (Ou **New → Static Site** manualmente com:)
   - **Root Directory:** `Arvore de natal`
   - **Build Command:** `pip install -r requirements-build.txt && pygbag --build .`
   - **Publish Directory:** `build/web`
3. A cada `git push` a Render refaz o build automaticamente.

## Estrutura

```
main.py                  # o jogo (o pygbag exige o nome main.py)
assets/fonts/            # fontes DejaVu embutidas (necessárias no navegador)
requirements.txt         # dependências para rodar no desktop
requirements-build.txt   # dependência para gerar a versão web
../render.yaml           # configuração de deploy da Render (na raiz do repositório)
```

Fontes: [DejaVu](https://dejavu-fonts.github.io/), licença livre (ver `assets/fonts/LICENSE-DejaVu.txt`).
