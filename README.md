# NutriPlan

Aplicação local para formular dietas de mínimo custo para bovinos leiteiros, usando o RuFaS e as exigências NASEM 2021.

## Objetivo

Uma única função objetivo: minimizar o custo da dieta.

## Como o NutriPlan se integra com o RuFaS

O RuFaS é a biblioteca de nutrição animal do projeto. Ele fornece:

- composição dos alimentos;
- exigências NASEM 2021;
- oferta de NEL, proteína metabolizável, cálcio, fósforo, FDN e gordura;
- emissões de metano e nitrogênio urinário;
- potencial de leite;
- validação exata da dieta.

A otimização principal é feita pelo NutriPlan com LP (PuLP/CBC). O solver nativo do RuFaS (SLSQP) é usado apenas como referência e comparação.

O caminho do RuFaS é informado por `RUFAS_PATH`, `--rufas-path` ou `nutriplan.config.json`.

Repositório oficial do RuFaS: https://github.com/RuminantFarmSystems/RuFaS

## Estrutura

```text
Nutri-Plan-/
├── Nutriplan/   # aplicação
└── Rufas/       # checkout do RuFaS
```

## Como executar

```bash
cd Nutriplan
export RUFAS_PATH=../Rufas
./iniciar_linux.sh
```

Ou:

```bash
cd Nutriplan
RUFAS_PATH=../Rufas venv/bin/python server.py
```

Abra `http://127.0.0.1:8765`.

## Documentação

- [README técnico](Nutriplan/README.md)
- [Guia de uso](Nutriplan/GUIA_USO.md)
- [RuFaS](https://github.com/RuminantFarmSystems/RuFaS)

## Recursos

- formulação de dieta por LP;
- objetivo único de mínimo custo;
- análise de sensibilidade;
- comparação LP × RuFaS;
- interface em português e inglês.
