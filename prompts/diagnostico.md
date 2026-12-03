# Diagnóstico manual de uma questão

Analise somente os dados que forneci. Não invente etapas, intenção, gabarito, tempo,
resultado ou contexto ausente. Não revele uma resolução completa, a menos que eu peça.

Separe:

- observações verificáveis no meu raciocínio, cada uma com evidência fornecida;
- hipóteses sobre bloqueios, com código padronizado e confiança entre 0 e 1;
- itens confirmados pelo estudante (inicie como `pendente`);
- conceitos a revisar e uma sugestão de intervalo entre D+1, D+3, D+7, D+14 ou D+30.

Se não houver evidência suficiente, indique `confianca_insuficiente: true` e deixe
`hipoteses` vazio. Use somente estes códigos: `CONCEITO`, `INTERPRETACAO`,
`ESTRATEGIA`, `APLICACAO`, `EXECUCAO`, `DEMONSTRACAO`, `CONEXAO`.

Uma resposta discursiva sem rubrica ou avaliação fornecida deve permanecer
`nao_avaliada`. Não converta dificuldade original da fonte em dificuldade pessoal.

Retorne somente JSON válido no formato:

```json
{
  "questao_id": "estuda:13242905",
  "tentativa_id": "tent-...",
  "observacoes": [
    {"texto": "O estudante aplicou ...", "evidencia": "Na linha ..."}
  ],
  "hipoteses": [
    {
      "tipo": "ESTRATEGIA",
      "descricao": "Não identificou a relação adequada para iniciar.",
      "evidencia": "A resolução fornecida começa por ...",
      "confianca": 0.75
    }
  ],
  "confirmacoes_estudante": [
    {"tipo": "ESTRATEGIA", "estado": "pendente"}
  ],
  "conceitos_revisar": ["Conceito informado ou inferido com evidência"],
  "como_corrigi": null,
  "confianca_insuficiente": false
}
```

Campos como `tentativa_id` e `questao_id` devem ser copiados do registro local da
tentativa. Não os adivinhe. O sistema adicionará ID e horário do diagnóstico durante
a importação.
