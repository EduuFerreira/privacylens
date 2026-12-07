# PrivacyLens AI

Prototipo academico (Grupo 3 — Disciplina de Inteligencia Artificial · IFSP Campus Pirituba · Orientador: Prof. Luiz Roberto Albano Junior) que resume termos de uso e politicas de privacidade e destaca trechos ligados a categorias de risco em linguagem acessivel para nao especialistas.

> **Aviso de uso e limites:** o sistema tem carater exclusivamente informativo, **nao emite parecer juridico** e pode conter imprecisoes. Confira sempre os trechos destacados diretamente no documento original. Ao utilizar a cota gratuita da API do Gemini, **nao envie dados pessoais, sensiveis ou confidenciais**; utilize apenas documentos publicos ou simulados.

---

## 1. Arquitetura e estrutura de pastas

O projeto segue arquitetura em camadas com **portas e adaptadores** (as dependencias apontam apenas para dentro; o dominio e puro, sem I/O, e o Streamlit e importado exclusivamente na camada `ui/`):

```text
privacylens/
├── app.py                        # Raiz de composicao e Simple Factory
├── requirements.txt
├── pytest.ini
├── .env.example
├── config/
│   ├── config.yaml               # Modelo Gemini, prompts, limites, cache e avaliacao
│   ├── categorias.yaml           # Categorias de risco e palavras-chave do baseline
│   ├── score_pesos.yaml          # Pesos e tetos do Score de Transparencia
│   ├── prompt_v1.txt             # Versao inicial do prompt
│   ├── prompt_v2.txt             # Versao refinada apos analise de erros iniciais
│   └── prompt_v3.txt             # Versao com varredura clausula a clausula e praticas_fora_escopo
├── privacylens/
│   ├── __main__.py               # Execucao via `python -m privacylens`
│   ├── cli.py                    # Script de linha de comando para arquivos locais
│   ├── domain/                   # Regras puras, sem I/O
│   │   ├── models.py             # Categoria, Achado, Relatorio, ScoreTransparencia
│   │   ├── grounding.py          # Checagem de ancoragem literal com normalizacao
│   │   └── score.py              # Calculo do Score de Transparencia (0 a 100)
│   ├── ports/                    # Contratos (typing.Protocol)
│   │   ├── llm.py                # LLMClient
│   │   └── fetcher.py            # DocumentFetcher
│   ├── application/              # Casos de uso
│   │   ├── analyzer.py           # AnalisadorService (validacao, retry JSON, ancoragem, score)
│   │   └── prompt_builder.py     # PromptBuilder
│   ├── adapters/                 # Implementacoes concretas e decoradores
│   │   ├── gemini_client.py      # SDK google-genai com saida estruturada e backoff 429
│   │   ├── fake_client.py        # FakeClient e FakeFetcher (testes sem internet)
│   │   ├── cached_client.py      # Cache em disco por (prompt, versao_prompt, modelo)
│   │   ├── logging_client.py     # Registro JSONL de modelo, latencia e tokens
│   │   ├── web_fetcher.py        # httpx + trafilatura (http/https, limites e fallback)
│   │   └── keyword_analyzer.py   # Strategy baseline por palavras-chave
│   └── ui/                       # Unico pacote que importa streamlit
│       ├── views.py              # View (abas Texto/URL, avisos fixos, JSON download)
│       └── controller.py         # Controller (callbacks, session_state, cache_resource)
├── eval/
│   ├── dataset/
│   │   ├── documentos/           # 10 documentos (doc_01.txt a doc_10.txt)
│   │   ├── anotacoes.csv         # Anotacoes de referencia (documento,categoria,trecho,observacao)
│   │   ├── zunzum.txt            # Documento ficticio de teste completo (Apendice A)
│   │   ├── zunzum.json           # Gabarito por clausula do Zunzum (Apendice B)
│   │   └── README.md             # Composicao e protocolo de dupla anotacao
│   ├── metrics.py                # Recall (estrito e tolerante), Precisao, F1, sem suporte, consistencia
│   ├── run_eval.py               # Comparacoes (keyword, prompt v1/v2/v3) e graficos
│   ├── likert_formulario.md      # Formulario Likert (1 a 5) e orientacoes eticas
│   ├── likert_respostas_template.csv
│   └── resultados/               # Tabelas CSV e graficos PNG gerados pela avaliacao
└── tests/
    ├── conftest.py
    ├── fixtures/                 # HTMLs salvos para testes offline do WebFetcher
    ├── unit/                     # Testes unitarios sem internet
    └── integration/              # Testes de integracao offline e smoke test `live`
```

---

## 2. Instalacao

Requisito: **Python 3.11+**.

No diretorio raiz do projeto (`privacylens/`):

```powershell
# 1. Criar e ativar ambiente virtual
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Instalar dependencias
pip install -r requirements.txt

# 3. Configurar chave da API do Gemini (para execucao com LLM real)
copy .env.example .env
```

Edite o arquivo `.env` e informe sua chave obtida no **Google AI Studio**:

```env
GEMINI_API_KEY=sua_chave_aqui
```

O modelo utilizado pode ser ajustado em `config/config.yaml` (`llm.modelo`, padrao `gemini-3.8-flash`) ou pela variavel `GEMINI_MODEL` no `.env`, apos verificar os limites de cota vigentes do seu projeto no Google AI Studio. Opcionalmente, `llm.nivel_raciocinio` e `llm.thinking_budget` permitem testar raciocinio reduzido (ex.: `"LOW"` ou `"MINIMAL"`).

---

## 3. Execucao da aplicacao

### Interface web (Streamlit)

```powershell
streamlit run app.py
```

A interface oferece:
- **Avisos fixos:** carater informativo (sem parecer juridico), conferencia no documento original e alerta para nao enviar dados pessoais/sensiveis.
- **Aba Colar texto:** validacao de texto vazio, curto ou acima do limite (`40.000` caracteres por padrao).
- **Aba Analisar por URL:** extracao do conteudo principal via `httpx` + `trafilatura`, com fallback claro orientando a colar o texto quando a pagina estiver bloqueada, vazia ou depender de JavaScript.
- **Relatorio estruturado:** resumo acessivel, Score de Transparencia, situacao por categoria (`Encontrada` ou `Sem evidencia suficiente`), citacao literal com indicador de ancoragem, limitacoes, metadados da execucao (modelo, latencia, tokens) e download em JSON.

### Linha de comando (CLI)

Para analisar um arquivo local pela linha de comando (gerando log em `logs/execucoes.jsonl`):

```powershell
python -m privacylens eval/dataset/documentos/doc_01.txt
```

Opcoes uteis:

```powershell
# Usar baseline por palavras-chave (sem chamar a API do Gemini)
python -m privacylens eval/dataset/documentos/doc_01.txt --abordagem keyword

# Testar versao especifica do prompt e salvar JSON
python -m privacylens eval/dataset/documentos/doc_01.txt --versao-prompt v1 --sem-cache --saida relatorio.json
```

---

## 4. Execucao dos testes

Por padrao (`pytest.ini`), os testes rodam **100% offline e sem chave de API** (testes marcados como `live` ficam desmarcados):

```powershell
# Rodar todos os testes unitarios e de integracao offline
pytest
```

Para executar tambem o teste de fumaca contra a API real do Gemini (requer `GEMINI_API_KEY` configurada no `.env` ou ambiente):

```powershell
pytest -m live
```

---

## 5. Reproducao da avaliacao (`eval/`)

O script `eval/run_eval.py` utiliza o mesmo `AnalisadorService` da aplicacao e gera tabelas CSV e graficos PNG em `eval/resultados/`.

```powershell
# Avaliacao principal com a API real do Gemini sobre os 10 documentos (compara keyword, prompt v1, v2 e v3 + consistencia + robustez)
python -m eval.run_eval --modo live

# Avaliacao focada no documento Zunzum (com opcoes de consistencia e raciocinio reduzido)
python -m eval.run_eval --modo live --conjunto zunzum --repeticoes-consistencia 3 --comparar-raciocinio

# Apenas baseline por palavras-chave (offline, sem API)
python -m eval.run_eval --modo keyword

# Simulacao offline ponta a ponta (valida geracao completa de CSVs e graficos antes de consumir cota)
python -m eval.run_eval --modo simulado
```

Parametros ajustaveis:
- `--conjunto`: `padrao` (10 documentos; padrao e base dos resultados principais), `zunzum` (Apendices A/B; documento de desenvolvimento) ou `todos` (mistura os dois e nao deve ser usado nos resultados principais).
- `--limiar 0.5`: limiar inicial de sobreposicao de tokens (F1/Dice) para o criterio de acerto entre achado e anotacao (reportado nos modos **estrito** como principal e **tolerante** como complementar).
- `--repeticoes-consistencia 3`: numero `N` de execucoes repetidas sem cache.
- `--doc-consistencia doc_01.txt`: documento usado no teste de consistencia (`zunzum.txt` quando `--conjunto zunzum`).
- `--comparar-raciocinio`: inclui no modo live uma execucao com `nivel_raciocinio="LOW"` para comparar qualidade e latencia.

### Avaliacao humana (Escala Likert)

Consulte `eval/likert_formulario.md` para o roteiro de aplicacao (escala de 1 a 5 e orientacoes eticas) e registre as respostas anonimizadas em `eval/likert_respostas_template.csv`. Ao rodar `eval/run_eval.py`, se houver respostas preenchidas, o resumo estatistico (`likert_resumo.csv`) e gerado automaticamente.

---

## 6. Criterios e limitacoes documentados

### Score de Transparencia (`config/score_pesos.yaml`)

- Pontuacao exploratoria de **0 a 100**, iniciando em `100` (formula vigente mantida sem alteracoes).
- Cada categoria configurada em `config/categorias.yaml` aplica uma penalidade proporcional a quantidade de achados ancorados encontrados (`penalidade_por_achado: 15`), limitada a um teto por categoria (`35` para compartilhamento de dados, `35` para concessao de direitos de conteudo e `30` para alteracao unilateral).
- Praticas registradas em `praticas_fora_escopo` passam pela mesma checagem de ancoragem literal, mas **nao alteram o Score de Transparencia**.
- **Limitacoes documentadas (Ajuste 4):** por depender da contagem de achados listados e da forma como o modelo separa ou agrupa clausulas, o score mede o volume de risco identificado nessas clausulas (zerando quando os tres tetos sao atingidos), e nao a transparencia global do documento; nao equivale a certificacao de seguranca ou conformidade legal. Se a variacao entre execucoes repetidas for alta, o grupo avaliara trocar a contagem por indicacao binaria por categoria.

### Criterios de ancoragem, acerto e telemetria

- **Ancoragem (`domain/grounding.py`):** normaliza Unicode (NFKC), espacos, quebras de linha e aspas tipograficas e verifica se `trecho_original` ocorre literalmente no texto original (aplicado tanto a `achados` quanto a `praticas_fora_escopo`). Trechos nao localizados sao sinalizados ao usuario e contabilizados na metrica *Afirmacoes sem suporte*.
- **Criterio de acerto (`eval/metrics.py`):** mesma categoria e sobreposicao minima configuravel (`limiar_sobreposicao: 0.5` inicial, a calibrar em 5 a 10 exemplos reais), reportado no modo **estrito** (1 achado <-> 1 clausula, metrica principal) e no modo **tolerante** (1 achado pode cobrir clausulas adjacentes anotadas, metrica complementar).
- **Latencia e tokens (`logs/execucoes.jsonl` e `MetadadosExecucao`):** registra `tokens_entrada`, `tokens_saida`, `tokens_raciocinio` (`thoughts_token_count`), `tokens_total`, `tentativas_llm`, `tempo_espera_segundos` (separado de `latencia_chamada_ms`) e `nivel_raciocinio`.

### Limitacoes do prototipo e cuidados com a API gratuita do Gemini

- Sem divisao em partes (*chunking*) nem RAG nesta versao: textos acima do limite configurado (`40.000` caracteres) exibem mensagem clara ao usuario.
- Paginas protegidas por bloqueios anti-bot ou renderizadas exclusivamente via JavaScript caem no fluxo alternativo de texto colado.
- **Termos da API do Gemini (Servicos Nao Pagos / cota gratuita):** a versao dos *Gemini API Additional Terms of Service* consultada na elaboracao do plano e de 25/09/2025 (`https://ai.google.dev/gemini-api/terms`); **antes da entrega, reler a versao vigente e registrar aqui a data da consulta**. Segundo essa versao, dados enviados na cota gratuita podem ser usados pelo Google para melhorar produtos e lidos por revisores humanos, nao devendo incluir informacoes pessoais, confidenciais ou sensiveis; alem disso, usuarios no EEE, Suica e Reino Unido exigem nivel pago caso o servico seja disponibilizado externamente. Por isso, este prototipo destina-se a execucao local com documentos publicos ou simulados.

### Limitacoes da avaliacao (leia antes de citar os resultados)

[#limitacoes-da-avaliacao-leia-antes-de-citar-os-resultados](#limitacoes-da-avaliacao-leia-antes-de-citar-os-resultados)

- **Documento de desenvolvimento x conjunto de avaliacao:** o Zunzum foi usado para ajustar os prompts e as descricoes das categorias (o prompt v3 e `config/categorias.yaml` citam situacoes que aparecem nele). Por isso o resultado no Zunzum **nao** mede desempenho em documentos novos. Os resultados principais devem vir dos 10 documentos (`--conjunto padrao`), e o Zunzum deve ser apresentado a parte.
- **Comparacao entre versoes de prompt:** as tres versoes recebem as mesmas descricoes de categoria de `config/categorias.yaml`, hoje ja ampliadas. A diferenca entre v1, v2 e v3 e, portanto, menor que a diferenca entre os prompts em si. Para comparar apenas os prompts, congele as descricoes (ou registre a limitacao). Com uma unica execucao por versao, diferencas de um achado (como o limitrofe 10.4) estao dentro da variacao entre execucoes.
- **Conjunto sintetico:** os 10 documentos sao simulados, curtos (cerca de 1 KB) e escritos sem acentos, com secoes tituladas pelo tema da categoria. Testam o fluxo, mas nao a dificuldade de politicas reais. Recomenda-se acrescentar 2 a 3 politicas publicas reais, anotadas pelo grupo.
- **Anotacoes:** o protocolo de dupla anotacao descrito em `eval/dataset/README.md` e um procedimento a ser cumprido pelos integrantes. Registre no relatorio quem anotou, se houve conciliacao e quais divergencias surgiram; se as anotacoes foram geradas por ferramenta e apenas revisadas, declare isso.
- **Score de Transparencia:** no Zunzum o score fica em 5/100 para todas as configuracoes (tetos atingidos), entao nao discrimina entre elas. E uma limitacao conhecida da formula vigente, mantida por decisao do grupo.
- **Escopo tecnico:** o servico mantem o ultimo registro de execucao em memoria (`ultima_execucao`), adequado ao uso local por uma pessoa; execucoes simultaneas na mesma instancia podem misturar metadados. A busca por URL aceita qualquer endereco http/https (inclusive de rede local), por isso o app nao deve ser exposto a terceiros sem restricoes adicionais.
