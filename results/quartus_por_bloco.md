# Área por bloco no Quartus

- Quartus Prime 25.1std.0 Build 1129 10/21/2025 SC Lite Edition
- Peça: 5CSEBA6U23I7, a Cyclone V da DE10-Nano
- Período pedido: 10 ns
- Uma semente só, a padrão do Quartus

Lido das seções "Fitter Resource Utilization by Entity" e "Fitter RAM Summary" de
`build/quartus/NOME/saida/rede.fit.rpt`, nos projetos que `experiments/quartus.py` compilou para
`results/quartus.md`: o topo sozinho, com as portas em pinos virtuais.

Nas tabelas de blocos, cada linha soma o bloco e tudo o que está dentro dele; entre parênteses vem o que é
só do bloco. Os ALMs são a coluna "ALMs needed" do relatório, e os próprios do topo são os dos pinos
virtuais. O nível é a distância até o topo. As colunas de memória contam só a memória em bloco (M10K): a
memória que o Quartus monta com ALMs e registradores aparece nas colunas de ALMs e de registradores.
Nenhum dos circuitos usa MLAB.

## tile_cnn_serie_m1

A NPU que o SIENA gera para a `tile_cnn` com 1 MAC, sozinha: 234 ALMs, 203 registradores, 1 bloco DSP,
43 M10K e 343744 bits de memória.

| bloco | nível | dentro de | ALMs (próprios) | registradores (próprios) | bits de memória | M10K | blocos DSP |
|---|---|---|---|---|---|---|---|
| `net_tile_cnn` | 0 |  | 234.0 (21.0) | 203 (0) | 343744 | 43 | 1 |
| `npu:u_npu` | 1 | `net_tile_cnn` | 213.0 (0.0) | 203 (0) | 343744 | 43 | 1 |
| `npu_act_mem:u_act` | 2 | `npu:u_npu` | 18.3 (18.3) | 8 (8) | 9216 | 1 | 0 |
| `npu_agu:u_agu` | 2 | `npu:u_npu` | 32.5 (32.5) | 38 (38) | 0 | 0 | 0 |
| `npu_fsm:u_fsm` | 2 | `npu:u_npu` | 15.7 (15.7) | 17 (17) | 0 | 0 | 0 |
| `npu_lanes_full:u_lanes` | 2 | `npu:u_npu` | 59.6 (11.9) | 65 (13) | 0 | 0 | 1 |
| `npu_out:u_out` | 2 | `npu:u_npu` | 5.2 (5.2) | 19 (19) | 0 | 0 | 0 |
| `npu_pad:u_pad` | 2 | `npu:u_npu` | 11.5 (11.5) | 1 (1) | 0 | 0 | 0 |
| `npu_window:u_window` | 2 | `npu:u_npu` | 15.5 (15.5) | 39 (39) | 0 | 0 | 0 |
| `ram:u_bias` | 2 | `npu:u_npu` | 0.0 (0.0) | 0 (0) | 6656 | 1 | 0 |
| `ram:u_commands` | 2 | `npu:u_npu` | 7.1 (7.1) | 14 (14) | 192 | 1 | 0 |
| `ram:u_weights` | 2 | `npu:u_npu` | 10.0 (0.0) | 2 (0) | 327680 | 40 | 0 |
| `requant_bank:u_requant` | 2 | `npu:u_npu` | 37.4 (0.0) | 0 (0) | 0 | 0 | 0 |

Abaixo do segundo nível, sem os invólucros `altsyncram` que o Quartus cria em volta de cada memória:

| bloco | nível | dentro de | ALMs (próprios) | registradores (próprios) | bits de memória | M10K | blocos DSP |
|---|---|---|---|---|---|---|---|
| `ram:u_ram` | 3 | `npu_act_mem:u_act` | 0.0 (0.0) | 0 (0) | 9216 | 1 | 0 |
| `mac:g_mac[0].u_mac` | 3 | `npu_lanes_full:u_lanes` | 47.8 (47.8) | 52 (52) | 0 | 0 | 1 |
| `mux_vgb:mux2` | 5 | `ram:u_weights` | 9.6 (9.6) | 0 (0) | 0 | 0 | 0 |
| `requant:g_lane[0].u_requant` | 3 | `requant_bank:u_requant` | 37.4 (37.4) | 0 (0) | 0 | 0 | 0 |

As memórias em bloco:

| memória | modo, como o Quartus informa | palavras x bits | bits | M10K | conteúdo inicial |
|---|---|---|---|---|---|
| `npu:u_npu/npu_act_mem:u_act/ram:u_ram` | Simple Dual Port | 512 x 18 | 9216 | 1 | nenhum |
| `npu:u_npu/ram:u_bias` | ROM | 256 x 26 | 6656 | 1 | `rede.net_tile_cnn1.rtl.mif` |
| `npu:u_npu/ram:u_commands` | Simple Dual Port | 8 x 24 | 192 | 1 | nenhum |
| `npu:u_npu/ram:u_weights` | ROM | 16384 x 20 | 327680 | 40 | `rede.net_tile_cnn0.rtl.mif` |
| soma | | | 343744 | 43 | |

A memória de pesos (`ram:u_weights`) ocupa 327680 bits em 40 M10K: 95% dos bits de memória e 40 dos 43 blocos.
São 16384 palavras de 20 bits para os 10944 pesos da rede (`networks/tile_cnn/rede_fixa.json`); em `pesos.hex`, 10929
palavras são diferentes de zero. A memória de vieses (`ram:u_bias`) é declarada com 256 palavras de 47 bits
para os 241 vieses da rede; em bloco ficaram 26 bits por palavra, 6656 bits em 1 M10K.

Na memória de comandos (`ram:u_commands`, 8 palavras de 52 bits) o Quartus dá o aviso crítico 127002: não lê
`comandos.hex` para a parte que vai para memória em bloco e a deixa em zero. Essa parte são 24 colunas de bits,
e o arquivo tem 24 colunas que valem zero em todas as palavras; os outros 224 bits ficam em lógica.
Conferido com um circuito à parte (`confere_comandos`, de `experiments/hits_online/hits_quartus.py`): os
224 bits em lógica são iguais aos do arquivo, e os bits que foram para memória em bloco são todos das colunas
que valem zero no arquivo.

## sapho_cnn_sapho

O SAPHO com a CNN em C±, em ponto flutuante de 32 bits, com o processador recompilado pelo YANC 9.1: 2521 ALMs,
2560 registradores, 3 blocos DSP, 50 M10K e 382292 bits de memória.

| bloco | nível | dentro de | ALMs (próprios) | registradores (próprios) | bits de memória | M10K | blocos DSP |
|---|---|---|---|---|---|---|---|
| `cnn_sapho` | 0 |  | 2521.0 (34.0) | 2560 (0) | 382292 | 50 | 3 |
| `processor:p_cnn_sapho` | 1 | `cnn_sapho` | 2487.0 (0.0) | 2560 (0) | 382292 | 50 | 3 |
| `core:core` | 2 | `processor:p_cnn_sapho` | 2473.0 (6.3) | 2558 (32) | 0 | 0 | 3 |
| `mem_data:mdata` | 2 | `processor:p_cnn_sapho` | 14.0 (0.0) | 2 (0) | 376160 | 48 | 0 |
| `mem_instr:minstr` | 2 | `processor:p_cnn_sapho` | 0.0 (0.0) | 0 (0) | 6132 | 2 | 0 |

Abaixo do segundo nível, sem os invólucros `altsyncram` que o Quartus cria em volta de cada memória:

| bloco | nível | dentro de | ALMs (próprios) | registradores (próprios) | bits de memória | M10K | blocos DSP |
|---|---|---|---|---|---|---|---|
| `instr_dec:id` | 3 | `core:core` | 21.0 (21.0) | 6 (6) | 0 | 0 | 0 |
| `instr_fetch:instr_fetch` | 3 | `core:core` | 82.7 (6.5) | 157 (0) | 0 | 0 | 0 |
| `pc:pc` | 4 | `instr_fetch:instr_fetch` | 8.5 (8.5) | 9 (9) | 0 | 0 | 0 |
| `prefetch:pf` | 4 | `instr_fetch:instr_fetch` | 9.0 (9.0) | 0 (0) | 0 | 0 | 0 |
| `stack:isp_blk.isp` | 4 | `instr_fetch:instr_fetch` | 58.2 (58.2) | 148 (148) | 0 | 0 | 0 |
| `io_ctrl:io_ports.io` | 3 | `core:core` | 0.3 (0.3) | 1 (1) | 0 | 0 | 0 |
| `mem_ctrl:mem_access.ac` | 3 | `core:core` | 26.2 (0.0) | 0 (0) | 0 | 0 | 0 |
| `rel_addr:ra_rd` | 4 | `mem_ctrl:mem_access.ac` | 12.7 (12.7) | 0 (0) | 0 | 0 | 0 |
| `rel_addr:ra_wr` | 4 | `mem_ctrl:mem_access.ac` | 13.3 (13.3) | 0 (0) | 0 | 0 | 0 |
| `stack:sp` | 3 | `core:core` | 805.9 (805.9) | 2054 (2054) | 0 | 0 | 0 |
| `ula:ula` | 3 | `core:core` | 1482.5 (0.0) | 242 (0) | 0 | 0 | 3 |
| `norm_mux:op_smx.norm_mux` | 4 | `ula:ula` | 249.6 (129.9) | 0 (0) | 0 | 0 | 0 |
| `ula_norm:ula_norm` | 5 | `norm_mux:op_smx.norm_mux` | 119.7 (104.7) | 0 (0) | 0 | 0 | 0 |
| `ula_lzc:lzc.lzc` | 6 | `ula_norm:ula_norm` | 14.7 (14.7) | 0 (0) | 0 | 0 | 0 |
| `ula_add:op_add.my_add` | 4 | `ula:ula` | 20.6 (20.6) | 0 (0) | 0 | 0 | 0 |
| `ula_denorm:op_denorm.denorm` | 4 | `ula:ula` | 104.2 (104.2) | 0 (0) | 0 | 0 | 0 |
| `ula_f2i:op_f2i.my_f2i` | 4 | `ula:ula` | 102.1 (102.1) | 0 (0) | 0 | 0 | 0 |
| `ula_fadd:op_fadd.my_fadd` | 4 | `ula:ula` | 81.8 (81.8) | 0 (0) | 0 | 0 | 0 |
| `ula_fdiv:op_fdiv.my_fdiv` | 4 | `ula:ula` | 675.6 (31.6) | 242 (0) | 0 | 0 | 0 |
| `div_array:arr` | 5 | `ula_fdiv:op_fdiv.my_fdiv` | 644.0 (644.0) | 242 (242) | 0 | 0 | 0 |
| `ula_fmlt:op_fmlt.my_fmlt` | 4 | `ula:ula` | 8.8 (8.8) | 0 (0) | 0 | 0 | 1 |
| `ula_i2f:op_i2f.my_i2f` | 4 | `ula:ula` | 67.3 (67.3) | 0 (0) | 0 | 0 | 0 |
| `ula_lan:op_lan.my_lan` | 4 | `ula:ula` | 12.8 (12.8) | 0 (0) | 0 | 0 | 0 |
| `ula_les:op_les.my_les` | 4 | `ula:ula` | 14.8 (14.8) | 0 (0) | 0 | 0 | 0 |
| `ula_mlt:op_mlt.my_mlt` | 4 | `ula:ula` | 7.0 (7.0) | 0 (0) | 0 | 0 | 2 |
| `ula_mux:ula_mux` | 4 | `ula:ula` | 116.9 (116.9) | 0 (0) | 0 | 0 | 0 |
| `ula_neg:op_negm.my_negm` | 4 | `ula:ula` | 16.0 (16.0) | 0 (0) | 0 | 0 | 0 |
| `ula_in1_ctrl:uic1` | 3 | `core:core` | 30.2 (30.2) | 33 (33) | 0 | 0 | 0 |
| `ula_in2_ctrl:uic_in2.uic2` | 3 | `core:core` | 17.6 (17.6) | 33 (33) | 0 | 0 | 0 |
| `decode_5la:decode2` | 5 | `mem_data:mdata` | 1.0 (1.0) | 0 (0) | 0 | 0 | 0 |
| `mux_2hb:mux3` | 5 | `mem_data:mdata` | 12.7 (12.7) | 0 (0) | 0 | 0 | 0 |

As memórias em bloco:

| memória | modo, como o Quartus informa | palavras x bits | bits | M10K | conteúdo inicial |
|---|---|---|---|---|---|
| `processor:p_cnn_sapho/mem_data:mdata` | Simple Dual Port | 11755 x 32 | 376160 | 48 | `db/rede.ram0_mem_data_f1c078d8.hdl.mif` |
| `processor:p_cnn_sapho/mem_instr:minstr` | ROM | 292 x 21 | 6132 | 2 | `db/rede.ram0_mem_instr_5d191b1a.hdl.mif` |
| soma | | | 382292 | 50 | |

A memória de dados (`mem_data:mdata`), onde ficam os pesos, tem 11755 palavras de 32 bits: 376160 bits em 48 M10K,
98% dos bits de memória. A de instruções (`mem_instr:minstr`) tem 292 palavras de 21 bits, 6132 bits em 2 M10K.

A pilha de dados (`stack:sp`, 64 palavras de 32 bits) não usa memória em bloco: são 805.9 ALMs e 2054
registradores, 32% dos ALMs e 80% dos registradores do circuito. A pilha de instruções (`stack:isp_blk.isp`,
16 endereços de retorno) ocupa 58.2 ALMs e 148 registradores. O divisor em ponto flutuante
(`ula_fdiv:op_fdiv.my_fdiv`) ocupa 675.6 ALMs e 242 registradores, 27% dos ALMs; o programa tem uma divisão só,
`fin(0) / SCALE_IN`, por uma constante.

## A memória de pesos e a de vieses nas cinco NPUs

Dos mesmos relatórios, para as cinco NPUs de `results/quartus.md`. "Declarada" é a memória como está em
`npu.v`; "em bloco" é o que o fitter pôs em M10K, sem as colunas de bits que valem o mesmo em todas as
palavras.

| circuito | pesos, declarada (palavras x bits) | pesos, em bloco (palavras x bits) | bits | M10K | palavras não nulas em `pesos.hex` | vieses, declarada (palavras x bits) | vieses, onde ficou |
|---|---|---|---|---|---|---|---|
| tile_cnn_serie_m1 | 16384 x 20 | 16384 x 20 | 327680 | 40 | 10929 | 256 x 47 | em bloco: 256 x 26, 6656 bits, 1 M10K |
| tile_cnn_serie_m2 | 8192 x 40 | 8192 x 39 | 319488 | 39 | 5488 | 128 x 94 | em lógica: 120.6 ALMs e 50 registradores |
| tile_cnn_serie_m4 | 4096 x 80 | 4096 x 77 | 315392 | 39 | 2760 | 64 x 188 | em lógica: 98.0 ALMs e 98 registradores |
| tile_cnn_serie_m8 | 2048 x 160 | 2048 x 153 | 313344 | 31 | 1396 | 32 x 376 | em lógica: 97.7 ALMs e 195 registradores |
| tile_cnn_serie_m16 | 1024 x 320 | 1024 x 299 | 306176 | 30 | 714 | 16 x 752 | em lógica: 176.0 ALMs e 353 registradores |

Nas cinco, a memória de pesos declarada tem 16384 posições de 20 bits (palavras x MACs) para os 10944 pesos da
rede.

Só na NPU de 1 MAC a memória de vieses foi para memória em bloco. Nas outras quatro ela é feita com ALMs e
registradores, e por isso não entra nos bits de memória de `results/quartus.md`.
