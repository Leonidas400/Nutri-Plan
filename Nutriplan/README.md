# NutriPlan — documentação e metodologia

Documento técnico do NutriPlan, aplicação local de Pesquisa Operacional para formular dietas de bovinos leiteiros com o motor RuFaS e as exigências NASEM 2021.

> **Guia rápido de uso:** [GUIA_USO.md](GUIA_USO.md) — como iniciar, preencher o animal, calcular a dieta, usar sensibilidade e comparação.

**Estado documentado:** novembro de 2026.

## 1. Visão geral

O NutriPlan é uma aplicação local em Python + HTML/JS que formula dietas de mínimo custo para bovinos leiteiros usando:

- **RuFaS** para a composição dos alimentos, as exigências NASEM 2021, as emissões e a avaliação final da dieta;
- **NASEM 2021** como padrão nutricional;
- **LP (PuLP/CBC)** como solver principal, com re-linearização iterativa das funções de energia e proteína;
- **SLSQP**, do SciPy, mantido como solver nativo do RuFaS para referência e comparação.

A otimização é feita **por animal/dia** com **uma única função objetivo**: minimizar o custo da dieta. A produção atual informada é a exigência e o piso; o LP não pode formular uma dieta que permita produção abaixo desse valor. Não há mais varredura nem maximização de leite no fluxo principal.

A interface permite alternar a apresentação entre **Por animal** e **Por rebanho**. No escopo de rebanho, os valores são multiplicados pela quantidade de animais informada; o solver continua trabalhando com um animal representativo.

## 2. Escopo

O NutriPlan aceita seis categorias:

| Categoria | Grupo RuFaS | Caminho nutricional |
| --- | --- | --- |
| Vaca de primeira lactação | `LAC_COW` | Lactante |
| Vaca multípara | `LAC_COW` | Lactante |
| Novilha I | `GROWING` | Crescimento |
| Novilha II | `GROWING` | Crescimento |
| Novilha III | `CLOSE_UP` | Crescimento |
| Vaca seca | `CLOSE_UP` | Seca |

As fases `fresh`, `early`, `mid` e `late` são classificações de interface para lactantes. Elas não alteram parâmetros nem selecionam modelos científicos diferentes; o cálculo usa os dias em lactação informados.

Bezerras e simulação completa de vida não fazem parte do escopo. Os estágios não lactantes usam exigências de mantença, crescimento, gestação e atividade, sem leite, sem piso e sem varredura de produção.

## 3. Requisitos e execução local

O NutriPlan usa um checkout do RuFaS instalado a partir de um caminho informado
pelo usuário. A estrutura esperada é:

```text
Nutri-Plan-/
├── Nutriplan/     # esta aplicação
├── Rufas/         # checkout do RuFaS
└── venv/          # ambiente legado, não usado pelo NutriPlan
```

O caminho do RuFaS é resolvido, nesta ordem:

1. argumento `--rufas-path`;
2. variável de ambiente `RUFAS_PATH`;
3. arquivo `Nutriplan/nutriplan.config.json` (copie `nutriplan.config.example.json`).

A partir da pasta `Nutriplan`:

```bash
export RUFAS_PATH=/caminho/para/Rufas
./iniciar_linux.sh
```

O inicializador cria `venv/`, instala o RuFaS em modo editável
(`pip install -e "$RUFAS_PATH"`), instala o NutriPlan e abre o servidor.
Também é possível passar o caminho como primeiro argumento:

```bash
./iniciar_linux.sh /caminho/para/Rufas
```

Ou, com o ambiente já instalado:

```bash
PYTHONPATH=. RUFAS_PATH=/caminho/para/Rufas venv/bin/python server.py
```

O servidor escuta em `127.0.0.1`, porta `8765`. A variável `PORT` permite outra porta.

A aplicação não depende de serviço externo para formular dietas. O navegador precisa de JavaScript. As preferências de idioma e tema ficam no armazenamento local do navegador.

## 4. Interface atual

A navegação tem seis abas: **Animal**, **Dieta otimizada**, **Resultados**, **Sensibilidade**, **Comparação** e **Metodologia**.

### 4.1 Animal

Reúne:

- categoria animal;
- subcategoria da lactação;
- peso corporal;
- peso adulto;
- escore de condição corporal;
- dias em lactação;
- ganho diário de novilha, quando aplicável;
- gestação e dia de gestação;
- intervalo entre partos;
- alojamento e distância percorrida;
- quantidade de animais;
- produção atual;
- composição do leite;
- fósforo do módulo de processo;
- emissões opcionais.

A produção atual é a exigência e o piso da dieta. A FDN da dieta não é digitada: ela é derivada da ração formulada.

### 4.2 Dieta otimizada

É a etapa de configuração do problema. O usuário define quais alimentos podem entrar na ração, seus preços e seus limites de inclusão.

A tela oferece:

- **Grupos recomendados**: alimentos separados em volumosos, energéticos, proteicos e minerais/corretivos;
- **Personalizado**: lista própria, com filtros e seleção manual;
- busca por nome;
- filtro por categoria RuFaS;
- filtro “somente selecionados”;
- prévia de composição do alimento;
- tabela editável de preços e limites;
- inclusão fixa;
- botão **Calcular dieta otimizada**.

Na tabela:

| Coluna | Significado |
| --- | --- |
| Ingrediente | Alimento selecionado. |
| Valor do preço | Preço em R$/kg de matéria natural. |
| Mín. kg MS/dia | Inclusão mínima em kg de matéria seca por animal/dia. |
| Máx. kg MS/dia | Inclusão máxima em kg de matéria seca por animal/dia. |
| Fixar | Define mínimo igual ao máximo, tornando a inclusão obrigatória. |
| Ação | Remove o alimento da lista. |

A seleção manual exige pelo menos dois alimentos e preço válido para todos. Se a seleção estiver vazia, o motor usa o conjunto recomendado que tenha preço cadastrado.

### 4.3 Resultados

A tela mostra a solução encontrada pelo solver. O seletor no topo alterna entre **Por animal** e **Por rebanho**; a troca não refaz a otimização.

Blocos exibidos:

1. **Custo e consumo** — cards com custo/dia, kg ingeridos, matéria seca e produção atual. Em estágios sem lactação, o card de produção não aparece.
2. **Exigências e restrições** — tabela única com limite inferior, oferta, limite superior e folga de cada nutriente.
3. **Emissões** — metano entérico e nitrogênio urinário.
4. **Composição da dieta** — barras de participação na MS e tabela com kg/dia, kg MS/dia e % MS.

Valores do rebanho são calculados como:

```text
valor do rebanho = valor por animal × quantidade de animais
```

O seletor altera apenas a apresentação, não o modelo de otimização.

### 4.4 Sensibilidade

A aba **Sensibilidade** mostra os duals e custos reduzidos do último LP, além de cenários de preço e disponibilidade. O solver padrão é o linear PuLP/CBC; a opção RuFaS usa o SLSQP.

### 4.5 Comparação

A aba **Comparação** executa o LP e o RuFaS no mesmo cenário e compara custo, DMI, leite permitido, ingredientes, folgas das restrições e tempo. A comparação é diagnóstica e não altera o resultado principal.

### 4.6 Metodologia

A aba Metodologia descreve a fundamentação NASEM/RuFaS, o modelo matemático, as restrições, o solver linear PuLP/CBC, o solver nativo de referência, as emissões, os estágios de vida e as limitações. Ela deve ser lida em conjunto com este documento.

## 5. Entradas e unidades

### 5.1 Dados do animal

| Entrada | Unidade | Uso |
| --- | --- | --- |
| Categoria animal | — | Seleciona o modelo fisiológico e o grupo RuFaS. |
| Peso corporal | kg | Manutenção, consumo, crescimento, minerais e emissões. |
| Peso adulto | kg | Peso esperado na maturidade; usado em crescimento e maturidade. Para vacas adultas pode ser igual ao peso corporal. |
| Escore de condição corporal | 1–5 | Estimativa de consumo e reservas. |
| Dias em lactação | dias | Exigências de lactação. |
| Dia de gestação | dias | Exigências de gestação. |
| Ganho diário de novilha | kg/dia | Exigências de crescimento. |
| Intervalo entre partos | dias | Contexto fisiológico. |
| Gordura do leite | % | Energia por kg de leite. |
| Proteína verdadeira do leite | % | Energia e proteína do leite. |
| Lactose | % | Energia por kg de leite. |
| Produção atual | kg/dia | Exigência e piso de produção; a dieta não pode reduzi-la. |
| Alojamento | Barn/Grazing | Energia de atividade. |
| Distância percorrida | m | Energia de atividade. |
| Fósforo do processo | g/dia | Componente da exigência de fósforo. |
| Quantidade de animais | cabeças | Multiplicação dos resultados do rebanho. |

### 5.2 Emissões

Os campos de metano entérico e nitrogênio urinário são opcionais. Se ambos ficarem vazios, o RuFaS estima as emissões a partir da dieta candidata. As emissões entram no cálculo de energia metabolizável e no potencial de leite.

## 6. Alimentos

O catálogo de composição é:

```text
../Rufas/input/data/feed/NASEM_Comp_with_TDN.csv
```

Ele contém matéria seca, proteína bruta, FDN, amido, gordura, minerais, frações proteicas e demais campos NASEM. A leitura é feita por `feed_library()` em `services/native_ration.py`.

O endpoint `/api/nasem-feeds` expõe o catálogo para a interface.

O modo automático usa a lista `RECOMMENDED_FEED_IDS` e somente alimentos com preço cadastrado. O modo manual usa os alimentos selecionados pelo usuário.

## 7. Preços e custo

### 7.1 Origem dos preços

Preços pré-cadastrados:

```text
data/feed_prices.csv
```

Formato:

```csv
rufas_id,price_brl_kg
1,2.8
```

O valor é interpretado como **R$/kg de matéria natural**. O usuário também pode informar o preço diretamente na tabela da aba Dieta otimizada.

A API aceita:

- `kg_as_fed`;
- `kg_dm`;
- `metric_ton_as_fed`;
- moeda de três letras;
- fonte, data e observações.

### 7.2 Conversão para matéria seca

O custo usado pelo solver é por kg de matéria seca:

```text
custo por kg MS = preço por kg natural / fração de MS
```

Exemplo:

- preço = R$ 1,20/kg natural;
- matéria seca = 40% (fração 0,40);
- custo por kg MS = 1,20 / 0,40 = R$ 3,00/kg MS.

Se a dieta usar 2 kg MS desse alimento:

```text
custo do alimento = 2 × 3,00 = R$ 6,00/animal/dia
```

A implementação está em `services/native_ration.py` e `services/prices.py`.

### 7.3 Custo total

O custo por animal/dia é:

```text
C = Σ x_i · c_i
```

Onde:

- `x_i` = kg MS do alimento `i` por animal/dia;
- `c_i` = custo por kg MS do alimento `i`.

O resultado inclui `cost_day` e `cost_month = cost_day × 30`. O custo do rebanho é apenas `cost_day × N` na interface.

## 8. Metodologia de otimização

### 8.1 Variáveis de decisão

Para cada alimento `i`:

```text
x_i = kg de matéria seca do alimento i por animal/dia
```

O vetor de decisão é contínuo. Não há variável binária de seleção. Os alimentos selecionados entram com limites mínimo e máximo.

Variáveis derivadas:

```text
q_i = x_i / (DM_i / 100)     # kg de matéria natural/dia
c_i = p_i / (DM_i / 100)     # R$/kg MS
```

### 8.2 Função objetivo

```text
minimizar C(x) = Σ c_i x_i
```

O objetivo é linear. As não linearidades estão nas restrições nutricionais e no potencial de leite.

### 8.3 Restrições

O solver usa o padrão NASEM do RuFaS com 11 restrições:

| Restrição | Forma geral |
| --- | --- |
| Energia líquida | oferta NEL ≥ exigência NEL |
| Proteína metabolizável mínima | oferta MP ≥ exigência MP |
| Proteína metabolizável máxima | oferta MP ≤ 1,5 × exigência de referência |
| Cálcio | oferta Ca ≥ exigência Ca |
| Fósforo | oferta P ≥ exigência P |
| FDN mínimo | FDN da dieta ≥ 25% MS |
| FDN máximo | FDN da dieta ≤ 45% MS |
| FDN de forragem | FDN de forragem ≥ 15% MS |
| Gordura | gordura da dieta ≤ 7% MS |
| Ingestão mínima | MS ingerida ≥ 70% da exigência de MS |
| Ingestão máxima | MS ingerida ≤ 130% da exigência de MS |

Além dessas:

- `l_i ≤ x_i ≤ u_i` para cada alimento;
- pelo menos dois alimentos distintos;
- preço obrigatório;
- piso de produção atual no potencial de leite.

Os limites de ingestão usam uma margem de 30%. As constantes de FDN, FDN de forragem, gordura e fator de proteína estão em `../Rufas/RUFAS/biophysical/animal/animal_module_constants.py`.

As restrições efetivas estão em `../Rufas/RUFAS/biophysical/animal/ration/ration_optimizer.py`. O arquivo `data/nutritional_constraint_rules.csv` serve à prévia e à visualização, não substitui o solver.

### 8.4 Solver linear principal

O solver principal é o **LP com PuLP/CBC**. A cada iteração, as funções não lineares de energia e proteína do RuFaS são linearizadas em torno da dieta corrente; o LP minimiza o custo e a solução é reavaliada com as funções exatas do RuFaS.

```python
problem = pulp.LpProblem("nutriplan_lp", pulp.LpMinimize)
problem += pulp.lpSum(c[i] * x[i] for i in feeds)
problem.solve(pulp.PULP_CBC_CMD(msg=False))
```

O solver nativo do RuFaS (**SLSQP**) permanece disponível apenas como referência, também com produção fixa e a custo mínimo.

### 8.5 Potencial de leite e piso

O sistema calcula o leite permitido pela própria dieta em duas rotas:

```text
leite_NEL = (EL_oferta − exigências não lactantes) ÷ energia por kg de leite
leite_MP  = (PM_oferta − PM não lactante) × 0,69 ÷ (proteína verdadeira/100 × 1000)
```

O leite permitido é o menor valor entre as duas rotas. Ele é uma **restrição**: se ficar abaixo da produção atual, a solução é rejeitada. Essa métrica é um teto do modelo NASEM 2021, não uma previsão biológica.

### 8.6 Objetivo único

Existe apenas uma função objetivo:

```text
minimizar  C(x) = Σ c_i x_i
```

A produção atual e o potencial de leite entram como restrições. Não há varredura de metas, fronteira custo × leite, alternativas ou tentativa de maximizar a produção. Se não houver dieta viável que mantenha o piso, o resultado é inviável.

### 8.7 Estágios não lactantes

Novilhas e vaca seca não têm leite nem piso de leite. A FDN da dieta é derivada da ração otimizada por iteração até convergir. O objetivo continua sendo o menor custo.

### 8.8 Análise de sensibilidade

A aba **Sensibilidade** e a rota `POST /api/sensitivity-analysis` oferecem:

- **Preços-sombra (duals)** e **custos reduzidos** do último LP;
- **restrições ativas** (folga próxima de zero);
- cenários de **preço** de um alimento;
- cenários de **disponibilidade** (excluir ou alterar mínimo/máximo).

O solver padrão é o **linear (PuLP/CBC)**; `solver: "rufas_native"` usa o SLSQP para comparação.

Unidades dos duals:

- energia líquida: moeda/Mcal;
- proteína metabolizável, Ca e P: moeda/g;
- consumo de MS: moeda/kg MS;
- piso de leite: moeda/kg de leite;
- FDN, FDN de forragem e gordura: moeda por unidade da expressão da restrição, com valor normalizado por 1% quando aplicável.

Os duals valem para a **última linearização** do SLP. Para mudanças grandes, o cenário re-resolvido é mais confiável. A sensibilidade não altera o objetivo único nem relaxa o piso de leite; cenário inviável é reportado como inviável.

### 8.9 Comparação LP × RuFaS

A aba **Comparação** e a rota `POST /api/solver-comparison` executam os dois solvers no mesmo cenário:

- mesmo animal, produção atual, alimentos, preços e limites;
- objetivo único de mínimo custo;
- piso de leite como restrição rígida;
- sem varredura ou maximização.

A resposta compara:

- custo/dia e custo/mês;
- DMI e leite permitido/margem;
- ingredientes em kg MS/dia;
- folgas e restrições ativas;
- exigências, emissões e contexto de FDN;
- tempo de execução e status de cada solver.

A comparação é diagnóstica: mostra diferenças entre o LP aproximado e o SLSQP nativo. Nenhum dos dois prova ótimo global do NASEM. Quando a FDN das dietas difere, a base de exigências de MP também difere; isso é reportado como aviso. A avaliação em um contexto comum de FDN fica como extensão futura.

## 9. Resultados e interpretação

O resultado principal é a solução de mínimo custo que mantém a produção atual. A tela de Resultados informa a produção de referência; o leite permitido pela dieta é usado internamente como piso e aparece nas abas Sensibilidade e Comparação.

A tela de Resultados permite:

- ver custo, consumo, matéria seca e produção atual;
- alternar entre animal e rebanho;
- conferir exigências e restrições em uma tabela única;
- ver a oferta de nutrientes;
- conferir emissões estimadas;
- analisar a composição da dieta;
- imprimir o resultado no escopo selecionado.

O valor do rebanho é uma agregação de apresentação. O modelo não otimiza animais com características diferentes.

## 10. API e mapa de arquivos

| Componente | Arquivo |
| --- | --- |
| Interface | `index.html` |
| Estilos | `styles.css` |
| Servidor HTTP | `server.py` |
| Solver linear | `services/linear_ration.py` |
| Linearização | `services/linearization.py` |
| Solver nativo de referência | `services/native_ration.py` |
| Comparação LP × RuFaS | `services/solver_comparison.py` |
| Análise de sensibilidade | `services/sensitivity.py` |
| Objetivo único e rejeição de metas | `services/objective.py` |
| Exigências NASEM | `services/nutrition.py` |
| Potencial de leite e piso | `services/milk_potential.py` |
| Preços | `services/prices.py` |
| Restrições nativas | `../Rufas/RUFAS/biophysical/animal/ration/ration_optimizer.py` |
| Catálogo de alimentos | `../Rufas/input/data/feed/NASEM_Comp_with_TDN.csv` |
| Preços padrão | `data/feed_prices.csv` |
| Perfis animais | `data/animal_profiles.csv` |

Rotas principais:

| Rota | Uso |
| --- | --- |
| `GET /api/nasem-feeds` | Catálogo de alimentos. |
| `POST /api/nutritional-requirements` | Exigências do animal. |
| `POST /api/linear-ration` | Formulação da dieta pelo solver linear (PuLP/CBC). |
| `POST /api/rufas-native` | Formulação da dieta pelo solver nativo do RuFaS (SLSQP), com produção fixa. |
| `POST /api/sensitivity-analysis` | Análise de sensibilidade pela API. |
| `POST /api/solver-comparison` | Comparação LP × RuFaS no mesmo cenário. |
| `POST /api/economic-comparison` | Comparação econômica pela API. |

## 11. Validação

A suíte Python cobre:

- fórmula de energia do leite;
- rotas NEL/MP;
- piso de produção e rejeição de redução de leite;
- solver linear PuLP/CBC;
- duals, custos reduzidos e cenários de sensibilidade;
- comparação LP × RuFaS (custo, ingredientes e restrições);
- rejeição dos campos antigos de maximização;
- novilha I/II/III e vaca seca;
- validação de composição;
- limites e inclusão fixa;
- contratos HTTP.

Comando (a partir da pasta `Nutriplan`):

```bash
MPLBACKEND=Agg PYTHONPATH=.:../Rufas RUFAS_PATH=../Rufas venv/bin/python -m unittest discover -s tests -q
```

O caso Guelph é usado como regressão computacional. A validação é computacional, não biológica de campo.

## 12. Limitações e otimalidade

Principais limitações:

- o LP usa re-linearização de primeira ordem para energia e proteína; a solução é validada com as funções exatas do RuFaS;
- o solver é linear, mas o problema original é não linear; não há certificado de ótimo global do modelo NASEM;
- um animal representativo, não o rebanho inteiro;
- preços e composições dependem dos dados informados;
- ausência de validação biológica de campo;
- produção fixa: o sistema não maximiza leite nem busca metas superiores;
- não otimiza lucro, margem, disponibilidade física ou curva de lactação;
- não simula o ciclo de vida completo.

Sem uma prova de equivalência ou um solver global, o texto correto é “melhor solução linear encontrada” ou “solução do LP re-linearizado”, não “ótimo global do NASEM”.

## 13. Referências

- National Academies of Sciences, Engineering, and Medicine. 2021. *Nutrient Requirements of Dairy Cattle: Eighth Revised Edition*. [DOI 10.17226/25806](https://doi.org/10.17226/25806).
- National Research Council. 2001. *Nutrient Requirements of Dairy Cattle: Seventh Revised Edition*. [DOI 10.17226/9825](https://doi.org/10.17226/9825).
- RuFaS — Ruminant Farm Systems. [Repositório](https://github.com/RuminantFarmSystems/RuFaS) e [documentação](https://ruminantfarmsystems.github.io/RuFaS/).
- IPCC. 2006. *Guidelines for National Greenhouse Gas Inventories*, volume 4, capítulo 10.
- PuLP. [Documentação](https://coin-or.github.io/pulp/).
- CBC. [COIN-OR Branch and Cut](https://github.com/coin-or/Cbc).
- SciPy. [SLSQP](https://docs.scipy.org/doc/scipy/reference/optimize.minimize-slsqp.html).
