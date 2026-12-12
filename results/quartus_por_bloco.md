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

A NPU que o SIENA gera para a `tile_cnn` com 1 MAC, sozinha, com o gerador do `main` (4f3ae4e): a memória de
pesos é uma ROM em 6 bancos, 5 de 2048 palavras e 1 de 1024, de 20 bits (10944 pesos). 255 ALMs, 212
registradores, 1 bloco DSP, 25 M10K e 246528 bits de memória. Nenhum arquivo de memória deixou de ser lido
(`nao_lidos` vazio, nenhum aviso 127002).

| bloco | nível | dentro de | ALMs (próprios) | registradores (próprios) | bits de memória | M10K | blocos DSP |
|---|---|---|---|---|---|---|---|
| `net_tile_cnn` | 0 |  | 254.5 (21.0) | 212 (0) | 246528 | 25 | 1 |
| `npu:u_npu` | 1 | `net_tile_cnn` | 233.5 (35.0) | 212 (6) | 246528 | 25 | 1 |
| `npu_act_mem:u_act` | 2 | `npu:u_npu` | 17.9 (17.9) | 8 (8) | 9216 | 1 | 0 |
| `npu_agu:u_agu` | 2 | `npu:u_npu` | 32.7 (32.7) | 38 (38) | 0 | 0 | 0 |
| `npu_fsm:u_fsm` | 2 | `npu:u_npu` | 15.3 (15.3) | 17 (17) | 0 | 0 | 0 |
| `npu_lanes_full:u_lanes` | 2 | `npu:u_npu` | 59.5 (12.0) | 66 (12) | 0 | 0 | 1 |
| `npu_out:u_out` | 2 | `npu:u_npu` | 5.2 (5.2) | 19 (19) | 0 | 0 | 0 |
| `npu_pad:u_pad` | 2 | `npu:u_npu` | 9.2 (9.2) | 2 (2) | 0 | 0 | 0 |
| `npu_window:u_window` | 2 | `npu:u_npu` | 12.2 (12.2) | 43 (43) | 0 | 0 | 0 |
| `ram:u_bias` | 2 | `npu:u_npu` | 0.0 (0.0) | 0 (0) | 12032 | 2 | 0 |
| `ram:u_commands` | 2 | `npu:u_npu` | 6.7 (6.7) | 13 (13) | 0 | 0 | 0 |
| `ram:u_weights_b0` | 2 | `npu:u_npu` | 0.0 (0.0) | 0 (0) | 40960 | 20 | 0 |
| `ram:u_weights_b1` | 2 | `npu:u_npu` | 0.0 (0.0) | 0 (0) | 40960 | 0 | 0 |
| `ram:u_weights_b2` | 2 | `npu:u_npu` | 0.0 (0.0) | 0 (0) | 40960 | 0 | 0 |
| `ram:u_weights_b3` | 2 | `npu:u_npu` | 0.0 (0.0) | 0 (0) | 40960 | 0 | 0 |
| `ram:u_weights_b4` | 2 | `npu:u_npu` | 0.0 (0.0) | 0 (0) | 40960 | 0 | 0 |
| `ram:u_weights_b5` | 2 | `npu:u_npu` | 0.0 (0.0) | 0 (0) | 20480 | 2 | 0 |
| `requant_bank:u_requant` | 2 | `npu:u_npu` | 39.2 (0.0) | 0 (0) | 0 | 0 | 0 |

Abaixo do segundo nível, sem os invólucros `altsyncram` que o Quartus cria em volta de cada memória:

| bloco | nível | dentro de | ALMs (próprios) | registradores (próprios) | bits de memória | M10K | blocos DSP |
|---|---|---|---|---|---|---|---|
| `ram:u_ram` | 3 | `npu_act_mem:u_act` | 0.0 (0.0) | 0 (0) | 9216 | 1 | 0 |
| `mac:g_mac[0].u_mac` | 3 | `npu_lanes_full:u_lanes` | 47.5 (47.5) | 54 (54) | 0 | 0 | 1 |
| `requant:g_lane[0].u_requant` | 3 | `requant_bank:u_requant` | 39.2 (39.2) | 0 (0) | 0 | 0 | 0 |

O mux que escolhe o banco não aparece em separado: os 35.0 ALMs e 6 registradores próprios de `npu:u_npu`, que
na rodada anterior eram 0, são em boa parte essa escolha (leitura do relatório, sem conferir nó a nó).

As memórias em bloco, como o "Fitter RAM Summary" as lista:

| memória | modo, como o Quartus informa | palavras x bits | bits | M10K | conteúdo inicial |
|---|---|---|---|---|---|
| `npu:u_npu/npu_act_mem:u_act/ram:u_ram` | Simple Dual Port | 512 x 18 | 9216 | 1 | nenhum |
| `npu:u_npu/ram:u_bias` | ROM | 256 x 47 | 12032 | 2 | `db/rede.ram0_ram_6d85e9f.hdl.mif` |
| `npu:u_npu/ram:u_weights_b0` | ROM | 2048 x 20 | 40960 | 20 | `db/rede.ram0_ram_49f0e728.hdl.mif` |
| `npu:u_npu/ram:u_weights_b1` | ROM | 2048 x 20 | 40960 | 20 | `db/rede.ram0_ram_96002a1d.hdl.mif` |
| `npu:u_npu/ram:u_weights_b2` | ROM | 2048 x 20 | 40960 | 20 | `db/rede.ram0_ram_967723a1.hdl.mif` |
| `npu:u_npu/ram:u_weights_b3` | ROM | 2048 x 20 | 40960 | 20 | `db/rede.ram0_ram_c9bae912.hdl.mif` |
| `npu:u_npu/ram:u_weights_b4` | ROM | 2048 x 20 | 40960 | 20 | `db/rede.ram0_ram_57b2ed97.hdl.mif` |
| `npu:u_npu/ram:u_weights_b5` | ROM | 1024 x 20 | 20480 | 2 | `db/rede.ram0_ram_4452dd63.hdl.mif` |

**Os bancos dividem blocos.** O "Fitter RAM Summary" dá 20 M10K para cada um dos cinco bancos de 2048, mas
a coluna "Location" mostra que são os mesmos 20 blocos nos cinco; o banco de 1024 fica em outros 2. Em
"Fitter Resource Utilization by Entity" os 20 aparecem todos em `u_weights_b0` e `u_weights_b1` a `b4`
ficam com 0. A síntese fez cada banco com 20 memórias de 1 bit (2048 x 1 nos cinco primeiros, 1024 x 1 no
último), e o fitter juntou numa M10K o mesmo bit dos cinco bancos de 2048 (5 x 2048 bits), e em 2 M10K os 20
bits do banco de 1024. No total:

| memória | palavras x bits | bits | M10K |
|---|---|---|---|
| pesos, bancos 0 a 4 | 5 x (2048 x 20) | 204800 | 20, juntos |
| pesos, banco 5 | 1024 x 20 | 20480 | 2 |
| vieses (`ram:u_bias`) | 256 x 47 | 12032 | 2 |
| ativações (`npu_act_mem:u_act/ram:u_ram`) | 512 x 18 | 9216 | 1 |
| soma | | 246528 | 25 |

Os pesos ocupam 22 M10K para 218880 bits declarados (10944 x 20); o banco 5 tem 704 palavras usadas de 1024.
Os `.mif` que o Quartus escreveu a partir dos `pesos_N.hex` têm 2037, 2047, 2047, 2048, 2047 e 703 palavras
diferentes de zero, 10929 ao todo, as mesmas dos arquivos.

A memória de vieses agora é uma ROM inferida direto, com as 47 colunas: 12032 bits em 2 M10K. Na rodada de
`quartus-area` ela saía da lógica com 26 colunas, 6656 bits em 1 M10K. A memória de comandos (8 x 52) não
vai para memória em bloco ("uninferred due to inappropriate RAM size") e fica em lógica, 6.7 ALMs e 13
registradores; por isso o aviso 127002 de `comandos.hex` sumiu.

## sapho_cnn_sapho

O SAPHO com a CNN em C±, em ponto flutuante de 32 bits, com o processador recompilado pelo YANC 9.1: 2521 ALMs,
2560 registradores, 3 blocos DSP, 50 M10K e 382292 bits de memória. São os mesmos números, bloco a bloco, da
rodada de `quartus-area`: o processador é o mesmo (impressões digitais conferidas).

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
