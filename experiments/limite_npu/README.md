# Limites da NPU: área, velocidade e ponto fixo

Ramo `otimizacao-npu`. Duas arquiteturas novas para a NPU, um quantizador e as provas dos limites. O `siena` não foi alterado: tudo está nesta pasta, e a explicação de cada otimização, com as provas dos limites, em `docs/limite_npu.pdf` (fonte em `docs/limite_npu/`).

**Para aplicar no `siena` depois:** cada uma das 16 otimizações tem no PDF uma ficha com o código novo, o que ela troca na NPU atual, do que depende e o cuidado a tomar. A seção 4 do PDF tem o mapa dos arquivos de hoje, as dependências, o que a NPU nova ainda não faz e uma ordem sugerida. O primeiro passo sugerido, escala por neurônio e largura provada, já foi testado na NPU atual em `na_atual.py`.

Não há Quartus nesta máquina: ALMs são estimativa (`alm.py`, 1,27 a 1,41 vez o Quartus em três circuitos, `results/calibra_alm.md`) e a frequência é a do ECP5. DSP, M10K e ciclos são contagens.

## Arquiteturas

| | faixa (`rtl/`) | peso | deslocamento |
|---|---|---|---|
| planos de bit | `planes_lane.v`: soma ou subtrai a entrada, sem DSP | dígitos +1/-1, um plano por passada, menos significativo primeiro | 1 bit por plano, no acumulador; exato (teorema 1) |
| peso inteiro | `planes_mac.v`: um produto registrado e a soma | WB bits, uma passada | fixo em toda a rede: fio |

Comum às duas: `planes_fseq.v` (sequenciador: ponteiros LFSR, fins de laço lidos das memórias), `planes_ram2.v` (ativações e as duas marcas, um M10K de duas portas), `planes_rom.v` (pesos), `planes_out.v` (seleção da faixa e saturação).

Formato: escala real por neurônio, viés como peso de uma entrada constante 2^M, preenchimento constante por canal no conteúdo inicial da memória de ativações.

## Arquivos

- `quant.py`: rede em float, troca do viés por posição por preenchimento constante.
- `planos.py`: formato inteiro das duas arquiteturas e o arredondamento calibrado.
- `gera.py`: escreve o circuito, as memórias e o testbench; prova a largura do acumulador por intervalos e confere as marcas.
- `experimento.py`: quantizações e circuitos finais. `jatos.py`: redes de jatos. `limites.py`: números das provas.
- `na_atual.py`: as otimizações só do gerador aplicadas na NPU atual, sem mudar o Verilog.
- `mede.py`, `alm.py`, `base.py`, `dominio.py`: medição, estimativa de ALMs, NPUs de partida, domínios de avaliação.
- `modulos.py`: ALMs por módulo, as quatro versões do controle e o caminho mais lento. As três primeiras versões estão em `rtl/antigos/`, só para leitura.
- `tabelas.py`: escreve `results/resultados.md` e as tabelas do documento a partir dos JSON.

## Refazer

    .venv/bin/python experiments/limite_npu/base.py
    .venv/bin/python experiments/limite_npu/experimento.py erros
    .venv/bin/python experiments/limite_npu/experimento.py circuitos p10_L1 p10_L8 m14_L4    # sem nomes: todos
    .venv/bin/python experiments/limite_npu/jatos.py
    .venv/bin/python experiments/limite_npu/limites.py
    .venv/bin/python experiments/limite_npu/modulos.py
    .venv/bin/python experiments/limite_npu/na_atual.py && .venv/bin/python experiments/limite_npu/na_atual.py erros
    .venv/bin/python experiments/limite_npu/tabelas.py && docs/limite_npu/compila.sh

## Verificação

Cada circuito é simulado no Verilator (registros com lixo na partida) e comparado bit a bit com `gera.referencia`, em inteiros do Python: pulsos, entradas uniformes em toda a faixa da porta e os extremos. Depois passa por `estresse.py`: buracos ao acaso em `x_valid`, janelas coladas e resets de um ciclo em qualquer instante, cada um seguido de uma janela conferida.

## Decisões da equipe

- Arredondamento calibrado (`mac_14`, `mac_18`, `planos_*`): sem treino, mas os inteiros dependem de exemplos de entrada. As linhas `_perto` são sem ele.

## Tentado e descartado

- Largura de peso por neurônio, repartida pela sensibilidade da saída: não melhorou o erro em relação a uma largura por camada.
- Dispensar a saturação provando por intervalos que nada estoura: a folga dos intervalos (3 a 10 vezes na `conv1d_1`) custa mais bits do que a saturação custa em LUTs.
- Descida por coordenadas na saída da rede, depois do arredondamento por camada: sem ganho.
