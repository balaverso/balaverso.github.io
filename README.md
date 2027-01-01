# Rumo Financeiro · por Balajhones

Página inicial: **Monitor de Mercado**, um painel educacional sobre o mercado financeiro brasileiro.

- `index.html`: Balajourney, o blog de diálogos em espanhol (página inicial). Os capítulos ficam em `capitulos.json`. Depois de mudar os capítulos, rode `python3 scripts/previas.py` para atualizar `c/<n>/`, a prévia de cada link compartilhado.
- `rumo-financeiro.html`: o painel (só leitura de `dados/mercado.json`, sem chaves nem APIs no navegador).
- `projecao.html`: projeção da inflação (Focus) e simulador de rendimento real.
- `manifest.webmanifest` e `sw.js`: permitem instalar o site no celular (funciona sem conexão com a última versão guardada).
- `js/rumo-comum.js` e `css/rumo.css`: código e estilos comuns às duas páginas (tema Light/Dark).
- `scripts/coleta.py`: coleta, normaliza e valida os dados (Yahoo Finance, Banco Central SGS e Focus, Tesouro Transparente e Google Notícias RSS).
- `.github/workflows/coleta.yml`: roda a coleta nos dias úteis (10h40, 12h40, 14h40, 16h40 e 18h40 de Brasília) e grava `dados/mercado.json`.

Para forçar uma coleta: aba **Actions** → "Coleta de dados do Monitor de Mercado" → **Run workflow**.
