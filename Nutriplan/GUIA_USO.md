# Guia de uso do NutriPlan

Este guia ensina a iniciar o NutriPlan e usar as telas de animal, dieta,
resultados, sensibilidade e comparação com o RuFaS. Para a metodologia
matemática completa, consulte o [README técnico](README.md).

## 1. O que é o NutriPlan

O NutriPlan formula dietas de **mínimo custo** para bovinos leiteiros usando:

- **RuFaS** para composição dos alimentos, exigências NASEM 2021, emissões e
  avaliação final da dieta;
- **LP (PuLP/CBC)** como solver principal, com re-linearização iterativa das
  funções de energia e proteína;
- **SLSQP**, do RuFaS, como solver nativo de referência.

O objetivo é único: **minimizar o custo da dieta**. A produção atual informada é
uma restrição rígida; o sistema não reduz a produção para baratear a dieta e
não faz varredura para maximizar leite.

## 2. Requisitos

- Python 3.12–3.13 (o venv do app já inclui as dependências).
- Um checkout do RuFaS com:
  - `RUFAS/`;
  - `input/data/feed/NASEM_Comp_with_TDN.csv`.
- Navegador com JavaScript.
- O venv do app em `NutriPlan/venv` (já criado neste projeto).

## 3. Como iniciar

### 3.1 Execução direta (mais rápida)

A partir de `NutriPlan/`:

```bash
cd /home/leonidas/projects/projeto-noronha/Nutri-Plan-/Nutriplan
RUFAS_PATH=../Rufas venv/bin/python server.py
```

Abra: **http://127.0.0.1:8765**

### 3.2 Launcher

```bash
cd /home/leonidas/projects/projeto-noronha/Nutri-Plan-/Nutriplan
RUFAS_PATH=../Rufas ./iniciar_linux.sh
```

O launcher cria/atualiza o venv, instala o RuFaS em modo editável, instala o
NutriPlan e abre o navegador.

### 3.3 Passar o caminho do RuFaS

O caminho é resolvido nesta ordem:

1. argumento `--rufas-path`;
2. variável `RUFAS_PATH`;
3. arquivo `nutriplan.config.json`.

Para usar o arquivo de configuração:

```bash
cd /home/leonidas/projects/projeto-noronha/Nutri-Plan-/Nutriplan
cp nutriplan.config.example.json nutriplan.config.json
```

### 3.4 Outra porta

```bash
PORT=8780 RUFAS_PATH=../Rufas venv/bin/python server.py
```

## 4. Visão geral da interface

O app tem seis abas:

1. **Animal** — dados fisiológicos e produção atual.
2. **Dieta otimizada** — alimentos, preços, limites e cálculo.
3. **Resultados** — custo, consumo, exigências, restrições e composição.
4. **Sensibilidade** — duals, custos reduzidos e cenários.
5. **Comparação** — LP × RuFaS no mesmo cenário.
6. **Metodologia** — documentação resumida.

## 5. Primeiro cálculo — passo a passo

1. Na aba **Animal**, escolha a categoria e preencha os campos obrigatórios.
   - Para vacas em lactação, selecione também a fase da lactação.
   - Preencha produção atual, gordura, proteína verdadeira e lactose.
   - Emissões de metano e nitrogênio urinário são opcionais; se ficarem em
     branco, o RuFaS estima a partir da dieta.
2. Na aba **Dieta otimizada**:
   - deixe a seleção vazia para o modo automático; ou
   - selecione manualmente pelo menos dois alimentos.
3. Confira preços por kg de matéria natural e limites em kg MS/dia.
4. Clique em **Calcular dieta de menor custo**.
5. Na aba **Resultados**, confira:
   - custo/dia e custo/mês;
   - matéria seca ingerida;
   - produção atual;
   - exigências, folgas e composição.

## 6. Exemplo demonstrativo Guelph

Este é o cenário usado nos testes. Ele serve para verificar se a instalação
está funcionando.

### 6.1 Valores para inserir na aba Animal

| Campo | Valor |
| --- | --- |
| Categoria animal | Vaca de primeira lactação |
| Fase da lactação | Meio da lactação |
| Peso corporal | 624,795 kg |
| Peso adulto | 700 kg |
| Escore de condição corporal | 3 |
| Dias em lactação | 100 |
| Gestante | marcar |
| Dia de gestação | 46 |
| Intervalo entre partos | 400 dias |
| Produção atual | 25,062 kg/dia |
| Gordura do leite | 4,55% |
| Proteína verdadeira | 3,66% |
| Lactose | 4,85% |
| Alojamento | Barn |
| Distância percorrida | 0 m |
| Fósforo do módulo de processo | 0,45 g/dia |
| Quantidade de animais | 1 |
| Metano entérico / N urinário | deixar em branco |

> **Peso adulto:** é o peso esperado na maturidade. Para vacas adultas, pode ser
> igual ao peso corporal; informe o valor no campo. Para primeira lactação e
> novilhas, use o peso adulto esperado ou a média adulta do rebanho.

### 6.2 Dieta automática

Deixe a seleção de alimentos **vazia**. O motor usa o conjunto recomendado com
preços cadastrados.

Valores esperados na interface:

| Indicador | LP | RuFaS |
| --- | --- | --- |
| Custo/dia | R$ 16,3311 | R$ 15,8675 |
| DMI | 18,9469 kg MS/dia | 18,4356 kg MS/dia |

A comparação mostra aproximadamente **+R$ 0,4635/dia (+2,92%)** para o LP.

### 6.3 Dieta manual (para testar sensibilidade)

Selecione estes cinco alimentos:

| ID | Alimento | Preço R$/kg natural | Mín. kg MS/dia | Máx. kg MS/dia |
| --- | --- | --- | --- | --- |
| 52 | Silagem de milho madura | 0,35 | 0 | 100 |
| 58 | Caroço de algodão integral | 0,80 | 0 | 100 |
| 60 | Farelo de caroço de algodão | 0,95 | 0 | 100 |
| 154 | Grão de sorgo seco e moído | 0,70 | 0 | 100 |
| 230 | Carbonato de cálcio | 0,095 | 0 | 100 |

Valores esperados:

| Indicador | LP | RuFaS |
| --- | --- | --- |
| Custo/dia | R$ 16,1766 | R$ 15,8675 |
| DMI | 18,7395 kg MS/dia | 18,4356 kg MS/dia |

**Observação:** os valores 16,0015 e 15,9044 que aparecem nos testes incluem uma
dieta anterior no payload do teste. A interface atual não tem campo de dieta
anterior; por isso os valores vistos na tela são os das tabelas acima.

## 7. Aba Dieta otimizada em detalhe

- **Grupos recomendados:** alimentos separados em volumosos, energéticos,
  proteicos e minerais/corretivos.
- **Personalizado:** lista livre com busca e filtros.
- **Preço:** em R$/kg de matéria natural.
- **Mín./Máx. kg MS/dia:** limites de inclusão.
- **Fixar:** copia o mínimo para o máximo.
- **Seleção vazia:** usa o conjunto recomendado que tenha preço.
- **Seleção manual:** exige pelo menos dois alimentos e preço válido.

O resultado pode incluir apenas um alimento; isso é permitido no solver linear.

## 8. Aba Resultados

- **Custo e consumo:** custo/dia, kg ingeridos, matéria seca e produção atual.
- **Exigências e restrições:** tabela única com limite inferior, oferta, limite
  superior e folga de cada nutriente.
- **Emissões:** metano entérico e nitrogênio urinário.
- **Composição:** participação na MS e quantidades por animal.

O piso de leite é verificado internamente; se a dieta não mantiver a produção
atual, ela é rejeitada.

## 9. Aba Sensibilidade

A sensibilidade **não muda o objetivo**. Ela mostra como o custo mínimo reage a
mudanças nos dados.

### 9.1 Duals e custos reduzidos

- **Preço-sombra:** quanto o custo mínimo muda por unidade adicional de uma
  restrição.
- **Custo reduzido:** efeito de forçar um alimento na dieta.
- **Restrições ativas:** folga próxima de zero.

Unidades:

- energia: moeda/Mcal;
- proteína, Ca e P: moeda/g;
- consumo: moeda/kg MS;
- piso de leite: moeda/kg de leite;
- FDN/gordura: valor normalizado por 1%.

Os duals são locais à última linearização do LP.

### 9.2 Cenários

- Precisa de **seleção manual de alimentos**.
- **Preço:** informe variações como `-20,-10,0,10,20`.
- **Disponibilidade:** base, excluir ou alterar mínimo/máximo.
- **Solver:** linear (padrão) ou RuFaS (SLSQP).

Exemplo com o alimento 52 (silagem de milho):

| Cenário | Custo/dia |
| --- | --- |
| Preço −10% | R$ 15,5445 |
| Preço 0% | R$ 16,1766 |
| Preço +10% | R$ 16,8088 |
| Excluir alimento 52 | inviável |
| Limite 1–10 kg MS | R$ 16,2968 |

Cenário inviável é exibido como inviável; a produção não é reduzida.

## 10. Aba Comparação

Executa os dois solvers no mesmo cenário:

- mesmo animal, produção, alimentos, preços e limites;
- objetivo de mínimo custo;
- piso de leite como restrição rígida.

A tela compara:

- custo/dia e custo/mês;
- DMI e leite permitido/margem;
- ingredientes em kg MS/dia;
- folgas e restrições ativas;
- FDN e tempo de execução.

Avisos comuns:

- o LP usou margem de segurança para garantir o piso;
- as dietas têm contextos de FDN diferentes.

A comparação é diagnóstica; nenhum dos solvers prova ótimo global do NASEM.

## 11. Aba Metodologia

Resume a fundamentação NASEM/RuFaS, o modelo de otimização, as restrições, o
solver linear, a sensibilidade e a comparação. Para detalhes matemáticos,
consulte o [README técnico](README.md).

## 12. API rápida

Com o servidor rodando:

| Rota | Uso |
| --- | --- |
| `GET /api/health` | Status da aplicação e do RuFaS |
| `GET /api/nasem-feeds` | Catálogo de alimentos |
| `POST /api/nutritional-requirements` | Exigências do animal |
| `POST /api/linear-ration` | Dieta pelo LP (PuLP/CBC) |
| `POST /api/rufas-native` | Dieta pelo SLSQP (produção fixa) |
| `POST /api/sensitivity-analysis` | Sensibilidade |
| `POST /api/solver-comparison` | Comparação LP × RuFaS |

Exemplo de health e catálogo:

```bash
curl -s http://127.0.0.1:8765/api/health
curl -s http://127.0.0.1:8765/api/nasem-feeds | head
```

Exemplo de cálculo e comparação:

```bash
cd /home/leonidas/projects/projeto-noronha/Nutri-Plan-/Nutriplan
RUFAS_PATH=../Rufas venv/bin/python - <<'PY'
import json, urllib.request
from tests.support import guelph_payload

BASE = 'http://127.0.0.1:8765'

def post(path, payload):
    request = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)

payload = guelph_payload()

linear = post('/api/linear-ration', payload)
print('LP:', linear.get('ok'), linear.get('cost_day'))

comparison = post('/api/solver-comparison', payload)
print('Comparação:', comparison.get('status'))
print('LP:', comparison['linear']['cost_day'])
print('RuFaS:', comparison['native']['cost_day'])
PY
```

## 13. Testes automatizados

```bash
cd /home/leonidas/projects/projeto-noronha/Nutri-Plan-/Nutriplan
MPLBACKEND=Agg PYTHONPATH=. RUFAS_PATH=../Rufas \
venv/bin/python -m unittest discover -s tests -q
```

Esperado: **57 testes OK**. Avisos de depreciação do PuLP/CBC não impedem o
funcionamento.

## 14. Problemas comuns

- **“RuFaS location not configured”**: defina `RUFAS_PATH` ou crie
  `nutriplan.config.json`.
- **Porta ocupada**: use `PORT=8780`.
- **Cenário de sensibilidade desabilitado**: selecione alimentos manualmente.
- **Warnings do PuLP**: `PULP_CBC_CMD`/`LpVariable` estão depreciados no PuLP
  3.3.2, mas o projeto fixa `pulp<4`.
- **Cenário inviável**: a dieta não atendeu às restrições exatas ou ao piso de
  leite; não significa que o custo foi reduzido.
- **LP mais caro que o RuFaS**: esperado; o LP usa linearização e margem de
  segurança.
- **Valores diferentes dos testes**: a interface não inclui a dieta anterior
  usada no payload de teste.

## 15. Limitações e boas práticas

- O solver é local; não há certificado de ótimo global.
- O LP aproxima energia e proteína por linearização de primeira ordem.
- A produção é fixa; o sistema não maximiza leite.
- O resultado pode usar um único alimento.
- Preços e composições dependem dos dados informados.
- A validação é computacional, não biológica de campo.
- Confira sempre preços, limites e composição antes de usar a dieta.

## 16. Glossário

- **DMI:** consumo de matéria seca.
- **NEL:** energia líquida de lactação.
- **MP:** proteína metabolizável.
- **FDN:** fibra em detergente neutro.
- **Dual/preço-sombra:** variação do custo por unidade de restrição.
- **Custo reduzido:** efeito marginal de forçar um alimento na dieta.
- **Piso de leite:** produção atual que a dieta não pode reduzir.

## 17. Onde está cada parte

| Componente | Arquivo |
| --- | --- |
| Interface | `index.html` |
| Servidor HTTP | `server.py` |
| Solver linear | `services/linear_ration.py` |
| Linearização | `services/linearization.py` |
| Solver nativo | `services/native_ration.py` |
| Sensibilidade | `services/sensitivity.py` |
| Comparação | `services/solver_comparison.py` |
| Objetivo único | `services/objective.py` |
| Preços padrão | `data/feed_prices.csv` |
| Perfis animais | `data/animal_profiles.csv` |

Para a documentação matemática e as limitações completas, consulte o
[README técnico](README.md).
