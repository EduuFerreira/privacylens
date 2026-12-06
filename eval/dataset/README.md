# Conjunto de Dados e Protocolo de Anotacao

Este diretorio contem o conjunto inicial de **10 documentos** (`documentos/doc_01.txt` a `doc_10.txt`) e suas anotacoes de referencia (`anotacoes.csv`), preparado conforme a Secao 7.1 do Plano de Implementacao.

## Composicao dos 10 documentos

| Faixa | Perfil | Quantidade |
|---|---|---|
| `doc_01.txt` a `doc_04.txt` | Documentos com **varias clausulas criticas** (todas as 3 categorias) | 4 |
| `doc_05.txt` a `doc_07.txt` | Documentos com **poucas clausulas criticas** (1 categoria critica e clausulas protetivas nas demais) | 3 |
| `doc_08.txt` a `doc_10.txt` | Documentos com **nenhuma clausula critica** (politicas transparentes com formulacoes negativas/protetivas) | 3 |

Os documentos atuais sao **simulados** (sem dados pessoais nem restricoes de direitos autorais) e podem ser substituidos ou complementados por documentos publicos reais mantendo o mesmo formato.

## Formato das anotacoes (`anotacoes.csv`)

Colunas obrigatorias:
- `documento`: nome do arquivo em `documentos/` (ex.: `doc_01.txt`)
- `categoria`: `id` exato da categoria definida em `config/categorias.yaml`
- `trecho`: citacao literal presente no documento
- `observacao`: justificativa ou nota de conciliacao

## Protocolo de dupla anotacao e conciliacao

1. Dois integrantes do grupo anotam independentemente os 10 documentos usando as categorias de `config/categorias.yaml`.
2. Divergencias de enquadramento ou fronteira de trecho sao conciliadas em sessao conjunta e registradas na coluna `observacao`.
3. O criterio de acerto e a sobreposicao minima configurada (`avaliacao.limiar_sobreposicao` em `config/config.yaml`) devem ser calibrados em 1 ou 2 documentos antes de consolidar a rodada final.
