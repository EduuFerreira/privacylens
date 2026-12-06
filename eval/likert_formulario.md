# Formulario de Avaliacao Humana (Escala Likert 1 a 5) — PrivacyLens AI

> **Orientacoes eticas institucionais (para validacao com o orientador):**
> - A participacao e voluntaria, anonima e sem coleta de dados pessoais sensiveis dos participantes.
> - Utilize apenas documentos publicos ou simulados nas sessoes de avaliacao.
> - Confirme com o orientador (Prof. Luiz Roberto Albano Junior) a dispensa ou necessidade de registro/termo de consentimento livre e esclarecido (TCLE) conforme as normas do IFSP antes da aplicacao com terceiros.

## Termo resumido de consentimento para o participante

"Voce esta participando de uma avaliacao academica do prototipo PrivacyLens AI (IFSP Campus Pirituba). O sistema gera resumos e destaca clausulas de risco em termos de uso e politicas de privacidade. Suas respostas serao registradas de forma anonima e utilizadas exclusivamente para avaliar a clareza, relevancia e compreensao das explicacoes geradas. O sistema e informativo e nao constitui parecer juridico."

---

## Instrucoes para o participante

Leia um documento de teste e o relatorio gerado pelo PrivacyLens AI (ou compare os trechos destacados com o texto original) e avalie cada afirmacao na escala de **1 a 5**:

- **1** — Discordo totalmente / Muito ruim
- **2** — Discordo parcialmente / Ruim
- **3** — Neutro / Regular
- **4** — Concordo parcialmente / Bom
- **5** — Concordo totalmente / Excelente

### Itens avaliados (Secao 7.2 do Plano)

1. **Compreensao do trecho (`compreensao_trecho`):**
   *"A exibicao do trecho original destacado e sua explicacao facilitaram compreender o que a clausula diz."* (1 a 5)
2. **Clareza da sintese (`clareza_sintese`):**
   *"O resumo geral e as explicacoes apresentadas sao claros e faceis de ler."* (1 a 5)
3. **Adequacao da linguagem a nao especialistas (`adequacao_linguagem`):**
   *"A linguagem utilizada evita jargoes juridicos dificeis e e adequada para pessoas sem formacao em Direito."* (1 a 5)
4. **Relevancia dos achados (`relevancia`):**
   *"Os trechos destacados pelo sistema correspondem a pontos realmente relevantes para o usuario do servico."* (1 a 5)
5. **Completude percebida (`completude`):**
   *"O relatorio cobriu adequadamente os pontos principais e deixou claros os limites e avisos de uso."* (1 a 5)
6. **Comentario aberto (opcional):**
   *"O que ficou confuso, faltou ou poderia melhorar?"*

---

## Registro das respostas

Preencha os resultados anonimizados no arquivo `eval/likert_respostas_template.csv` e utilize `eval.metrics.resumir_likert` (ou o script `eval/run_eval.py` quando houver respostas preenchidas) para calcular medias, medianas e desvios padrao.
