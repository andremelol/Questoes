# Sistema pessoal de estudos

O uso normal mantém os JSONs originais em `data/`. Os comandos `normalize` e
`reprocess` alteram os arquivos explicitamente; o segundo cria backups antes
de sobrescrevê-los.

O download inclui apenas Matemática, Física, Química, Português, Literatura e
Inglês. Para aplicar esse filtro aos arquivos que já estão em `data/` e
padronizar o campo `instituicao` sem baixar novamente:

```powershell
python main.py normalize --data data
```

## Padronizar nomes dos JSONs

Para gerar uma prévia dos nomes no formato `instituicao_ano_fase.json`, usando
somente os números encontrados no campo `fase`:

```powershell
python main.py rename-jsons --data data
```

Depois de conferir a prévia, execute a alteração:

```powershell
python main.py rename-jsons --data data --apply
```

O comando atua apenas nos JSONs diretamente dentro de `data/`. Se mais de um
arquivo resultar no mesmo nome, o `prova_id` numérico é acrescentado para evitar
conflitos. Arquivos com metadados inválidos e destinos já existentes são
reportados sem sobrescrever arquivos.

## Preparação

```powershell
python -m pip install -r requirements.txt
```

## Baixar novas provas

O comando `download` usa a API Estuda.com para localizar provas dos 12
vestibulares configurados e salva apenas questões de Matemática, Física,
Química, Português, Literatura e Inglês. A autenticação lê `ESTUDA_TOKEN`,
`ESTUDA_USUARIO` e `ESTUDA_SENHA` do ambiente ou do `.env` na raiz do projeto;
tokens renovados ficam apenas em memória.

```powershell
python main.py download
python main.py download --inst ITA
python main.py download --inst ITA --force
```

Por padrão, arquivos já baixados não são substituídos. `--force` atualiza a
prova e preserva metadados locais que não vêm na página pública. Para validar
ou reprocessar arquivos existentes sem autenticação, use `reprocess`.

## Auditoria

```powershell
python main.py audit
python main.py audit --verify-remote-images
```

O segundo comando testa as URLs externas de imagem únicas com baixa concorrência e pode demorar. O relatório fica em `data/auditorias/auditoria_catalogo.json`.

## Validar fórmulas LaTeX

O validador percorre os enunciados, alternativas e textos-base dos JSONs,
inspeciona a estrutura das expressões nas URLs de fórmula e identifica LaTeX
textual que o navegador não renderizaria automaticamente:

```powershell
python main.py validate-latex --data data
```

Para também baixar e verificar as imagens de fórmula (SVG/PNG), use
`--remote`. Essa checagem pode levar mais tempo devido ao número de URLs únicas.
O relatório é salvo em `data/auditorias/latex_validation.json`.

## Reprocessar JSONs existentes

O reprocessador fica em `estudos/` e usa a rota pública de impressão das provas,
sem autenticação. Primeiro, valide todos os arquivos sem sobrescrevê-los:

```powershell
python main.py reprocess --data data --dry-run
```

Para reprocessar e atualizar todos os JSONs:

```powershell
python main.py reprocess --data data
```

Antes de cada alteração, o arquivo original é copiado para
`data/backups/reprocessamento-<data>/`. Uma pasta alternativa pode ser definida
com `--backup`. Erros por arquivo são listados e resultam em código de saída
não zero; arquivos que falharem permanecem intactos. Também é possível executar
o módulo diretamente com `python -m estudos.reprocessamento --data data`.
Se a execução for interrompida, use a mesma pasta indicada por `--backup` com
`--resume` para continuar sem repetir arquivos já gravados.

```powershell
python main.py reprocess --data data --backup data/backups/reprocessamento-<data> --resume
```

## Gerar prova

O arquivo de seleção define quantas questões serão escolhidas por disciplina e
quais critérios o gerador deve aplicar. Salve a configuração em UTF-8, por
exemplo como `selecao.json`, e gere a prova com:

```json
{
  "quantidade_por_disciplina": {
    "Matemática": 1,
    "Física": 1,
    "Química": 1,
    "Português": 1,
    "Literatura": 1,
    "Inglês": 1
  },
  "topicos": {},
  "dificuldade": {},
  "instituicoes_pesos": {"ITA": 3, "IME": 2},
  "dificuldade_fonte_map": {},
  "excluir_questoes_usadas": true,
  "semente": 42
}
```

```powershell
python main.py generate --selection selecao.json
```

O exemplo pede seis questões no total: uma por disciplina. Como `ITA` e `IME`
estão listados em `instituicoes_pesos`, somente questões dessas instituições
podem entrar na prova. O valor `42` em `semente` torna a parte aleatória
repetível quando a base e a configuração permanecem iguais.

### Formato e regras gerais

- O conteúdo precisa ser um objeto JSON válido. JSON não aceita comentários
  nem vírgula depois do último item.
- As chaves são sensíveis a erros de digitação: campos desconhecidos são
  rejeitados, assim como campos com tipos incompatíveis.
- Os nomes das disciplinas devem corresponder às disciplinas do catálogo. A
  comparação não diferencia maiúsculas de minúsculas; espaços no início e no
  fim de strings são removidos.
- `quantidade_por_disciplina` é obrigatório, não pode estar vazio e cada
  quantidade precisa ser maior que zero. A quantidade total da prova é a soma
  desses valores.
- Os filtros por disciplina são opcionais. Uma disciplina ausente de um filtro
  não recebe aquele filtro.
- Uma lista vazia ou um objeto vazio normalmente significa “não restringir”
  por aquele critério.
- A quantidade solicitada precisa estar disponível depois da aplicação de
  todos os filtros. Se não estiver, a geração falha e informa, por disciplina,
  quantas questões foram solicitadas e quantas ficaram disponíveis.

### Referência dos campos

| Campo | Tipo | O que controla |
| --- | --- | --- |
| `quantidade_por_disciplina` | objeto de nome de disciplina para inteiro | Quantas questões selecionar em cada disciplina. É obrigatório e cada valor deve ser positivo. |
| `topicos` | objeto de nome de disciplina para lista de strings ou `null` | Restringe a disciplina aos tópicos indicados. Basta a questão corresponder a um dos nomes da lista. |
| `dificuldade` | objeto de nome de disciplina para string | Define como selecionar pela dificuldade. As opções são `facil`, `intermediaria`, `dificil`, `muito_dificil`, `misto`, `aleatorio` e `qualquer`. |
| `instituicoes_pesos` | objeto de nome de instituição para número positivo | Com objeto não vazio, limita a seleção às instituições listadas e usa os números como pesos relativos de seleção. |
| `anos_por_disciplina` | objeto de nome de disciplina para lista de inteiros ou `null` | Restringe às questões cujo ano esteja na lista. |
| `fases_por_disciplina` | objeto de nome de disciplina para lista de strings ou `null` | Restringe às fases cujos valores estejam na lista. |
| `tipos_por_disciplina` | objeto de nome de disciplina para lista de strings ou `null` | Restringe aos tipos de questão cujos valores estejam na lista. |
| `dificuldade_fonte_map` | objeto de valor original de dificuldade para faixa normalizada | Traduz valores de dificuldade da fonte para as faixas usadas pelo filtro de dificuldade. |
| `excluir_questoes_usadas` | booleano | Quando `true`, exclui questões já presentes em manifestos de provas geradas com status `gerada`. O padrão é `true`. |
| `semente` | inteiro ou `null` | Controla a aleatoriedade. Usar o mesmo valor com a mesma base e configuração permite repetir a seleção; `null` ou omissão não fixa a semente. |

#### Quantidade por disciplina

As chaves são os nomes das disciplinas e os valores são as quantidades
desejadas. Por exemplo:

```json
{
  "quantidade_por_disciplina": {
    "Matemática": 10,
    "Física": 8
  }
}
```

Esse objeto solicita 18 questões. O catálogo precisa conter pelo menos essa
quantidade para cada disciplina depois de considerados os filtros. O nome da
disciplina deve ser compatível com o cadastro do catálogo; a busca ignora
diferenças entre maiúsculas e minúsculas.

#### Tópicos

Informe uma lista de nomes por disciplina:

```json
{
  "topicos": {
    "Matemática": ["Funções", "Logaritmos"],
    "Física": ["Cinemática"]
  }
}
```

A questão é elegível se tiver pelo menos um dos nomes pedidos entre seus
tópicos. A comparação dos nomes ignora maiúsculas e minúsculas, mas não faz
busca parcial nem considera automaticamente o caminho completo de hierarquia
como um único nome. Use os nomes que aparecem nos tópicos do catálogo. `[]`,
`null` ou a ausência da disciplina não restringem os tópicos.

#### Dificuldade

Para filtrar por uma faixa específica, configure a faixa na disciplina e
preencha `dificuldade_fonte_map` com os valores que aparecem nos dados da fonte:

```json
{
  "dificuldade": {
    "Matemática": "facil",
    "Física": "dificil"
  },
  "dificuldade_fonte_map": {
    "1": "facil",
    "2": "intermediaria",
    "3": "dificil",
    "4": "muito_dificil"
  }
}
```

As faixas normalizadas aceitas são:

- `facil`
- `intermediaria`
- `dificil`
- `muito_dificil`

As chaves do mapa são convertidas para texto ao comparar com o valor de
dificuldade original da questão. Os valores do mapa precisam ser uma das quatro
faixas acima. **O mapa deve refletir os valores reais da fonte**: o programa não
deduz nem calibra automaticamente o que cada código numérico significa.
Questões sem valor de dificuldade ou sem mapeamento correspondente não entram
quando uma faixa específica é solicitada. Uma faixa específica sem mapa causa
erro, em vez de produzir uma seleção enganosa.

Outros modos:

- `aleatorio` (padrão quando a disciplina não aparece no objeto): não filtra
  por dificuldade; distribui as questões sem separar por faixa de dificuldade.
- `qualquer`: também não filtra por dificuldade.
- `misto`: não converte as dificuldades da fonte em faixas normalizadas. O
  gerador distribui entre os valores originais presentes, sem afirmar que eles
  são comparáveis ou calibrados.

#### Instituições e pesos

Exemplo:

```json
{
  "instituicoes_pesos": {
    "ITA": 3,
    "IME": 2
  }
}
```

Se o objeto não estiver vazio, ele também funciona como uma lista de
instituições permitidas: uma instituição que não aparece nele não será
selecionada. Os nomes precisam corresponder aos nomes usados pelo catálogo.
Cada peso deve ser maior que zero. Um peso maior aumenta a chance de uma
questão daquela instituição ser escolhida, mas **não garante uma proporção
exata nem uma quantidade mínima**. Os pesos são aplicados entre todas as
instituições disponíveis na disciplina; após escolher a instituição, o gerador
prioriza grupos de tópico e dificuldade menos usados daquela instituição.

Com `instituicoes_pesos: {}`, não há filtro de instituição; todas as
instituições disponíveis podem ser usadas com peso padrão igual a 1.

#### Ano, fase e tipo

Os três filtros opcionais são definidos por disciplina. Para combinar valores
permitidos, passe uma lista:

```json
{
  "anos_por_disciplina": {
    "Matemática": [2022, 2023, 2024]
  },
  "fases_por_disciplina": {
    "Matemática": ["1"]
  },
  "tipos_por_disciplina": {
    "Física": ["múltipla escolha"]
  }
}
```

Uma questão precisa corresponder a um dos valores listados em cada filtro
configurado para a sua disciplina. Os valores são comparados aos dados do
catálogo; confirme a grafia e o tipo dos valores na base antes de restringir a
seleção. Lista vazia, `null` ou ausência da disciplina não aplicam restrição.

#### Exclusão de questões já usadas

Com `excluir_questoes_usadas: true`, o gerador consulta os manifestos em
`<data>/provas_geradas/` e evita reutilizar tanto o mesmo `questao_id` quanto
conteúdo identificado pelo mesmo `fingerprint`. São consideradas provas com
status `gerada`. Isso vale entre gerações que compartilham a mesma pasta de
dados. Se a opção for `false`, questões de provas anteriores podem ser
selecionadas novamente.

#### Semente e repetibilidade

Uma semente inteira, como `42`, inicializa o gerador aleatório. Com os mesmos
dados de entrada, a mesma configuração e a mesma semente, a seleção é
repetível. Alterar a base, a ordem/ conteúdo do catálogo ou qualquer filtro pode
alterar o resultado. Sem semente, a seleção pode variar entre execuções.

### Exemplo completo com filtros opcionais

O exemplo abaixo mostra todos os campos aceitos. Ajuste nomes, anos, fases,
tipos e valores de dificuldade para corresponder ao seu catálogo:

```json
{
  "quantidade_por_disciplina": {
    "Matemática": 10,
    "Física": 10,
    "Química": 10,
    "Português": 10,
    "Literatura": 10,
    "Inglês": 10
  },
  "topicos": {
    "Matemática": ["Funções", "Logaritmos"]
  },
  "dificuldade": {
    "Matemática": "misto",
    "Física": "aleatorio"
  },
  "instituicoes_pesos": {
    "ITA": 3,
    "IME": 2
  },
  "anos_por_disciplina": {
    "Matemática": [2022, 2023, 2024]
  },
  "fases_por_disciplina": {
    "Matemática": ["1"]
  },
  "tipos_por_disciplina": {
    "Física": ["múltipla escolha"]
  },
  "dificuldade_fonte_map": {
    "1": "facil",
    "2": "intermediaria",
    "3": "dificil",
    "4": "muito_dificil"
  },
  "excluir_questoes_usadas": true,
  "semente": 42
}
```

Para manter os filtros opcionais desligados, use `{}` (como no exemplo
original) ou omita esses campos; para não filtrar uma disciplina específica,
omita-a do objeto correspondente.

### Gerar e localizar os arquivos

Com a configuração salva como `selecao.json`:

```powershell
python main.py generate --selection selecao.json
```

Use `--data` para escolher outra pasta de dados, se necessário:

```powershell
python main.py generate --data data --selection selecao.json
```

Cada prova salva o HTML e o manifesto em
`data/provas_geradas/<prova_id>/`. O HTML inclui um botão para abrir a janela
de impressão do navegador. O manifesto registra a configuração usada, os
identificadores e a ordem das questões, o total e a contagem por disciplina.
O comando também imprime esse manifesto no terminal.

### Problemas comuns

- **JSON inválido:** valide aspas, vírgulas, chaves e colchetes; não use
  comentários ou vírgula final.
- **Campo não reconhecido:** confira a grafia exata do nome da chave.
- **Faixa de dificuldade não reconhecida:** use um dos quatro nomes de faixa
  ou os modos `misto`, `aleatorio` e `qualquer`.
- **Faixa específica sem mapa:** configure `dificuldade_fonte_map` com os
  valores reais da fonte; o sistema não inventa uma equivalência.
- **Questões insuficientes:** confira a quantidade pedida, a grafia dos
  filtros e a disponibilidade de questões que atendam a todos eles. Para
  reutilizar questões de provas anteriores, altere conscientemente
  `excluir_questoes_usadas` para `false`.
- **Prova sem questões de uma instituição:** confirme se o nome está escrito
  exatamente como no catálogo e se há questões que também atendem aos outros
  filtros.

## Tentativas e diagnóstico manual

Registre uma tentativa com `python main.py record-attempt --json tentativa.json`. `nivel_ajuda` aceita 0 (autônomo) até 5. Questões discursivas sem rubrica devem permanecer `nao_avaliada`.

Use o contrato de saída em `prompts/diagnostico.md` e importe o JSON manual:

```powershell
python main.py import-diagnosis --attempt-id tent-... --json diagnostico.json
python main.py due-reviews
```

As tentativas, diagnósticos e revisões ficam em arquivos JSONL separados sob `data/historico/`. Não existe integração de IA por API.

## Dashboard

```powershell
python -m streamlit run dashboard/app.py
```

O dashboard apresenta amostras pequenas como evidência insuficiente, separa desempenho de autonomia e não converte dificuldade da fonte em dificuldade calibrada automaticamente.

## Testes

```powershell
python -m unittest discover -s tests -v
```
