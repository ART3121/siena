# Overlays programáveis (NPUs) abertos e acadêmicos para redes neurais em FPGA, estado em dezembro de 2026

Convenção de procedência usada em todas as seções:

- **[LIDO]**: fonte primária cujo texto integral foi baixado e da qual li as seções citadas (artigo em PDF convertido para texto, ou arquivos do repositório clonado em 2026-12-03).
- **[PÁGINA]**: página de documentação ou do GitHub lida por extração automática; o texto citado veio dela, mas não li o resto do site.
- **[API]**: metadado obtido da API do GitHub em 2026-12-03.
- **[TRECHO]**: só resultado de busca ou resumo, texto integral não lido. Tratar como pista, não como fato.
- **[MEMÓRIA]**: conhecimento prévio meu, não conferido nesta pesquisa.
- Inferências ficam na subseção "Inferências" e dizem de que foram deduzidas.

Datas de commit são do committer, em UTC.

## 1. VTA (Versatile Tensor Accelerator, Apache TVM)

### Takeaway
VTA é um gabarito de acelerador com ISA de dois níveis (tarefa e microcódigo), parametrizado por um JSON de onze campos, com implementações em Chisel e em HLS C++ da Xilinx mais uma em OpenCL da Intel. Está abandonado: o último commit de código no repositório de hardware é de janeiro de 2022 e o diretório `vta` saiu da árvore do TVM entre as versões 0.18.0 e 0.19.0.

### Cited Findings
- Arquitetura: quatro módulos, fetch, load, compute e store, que se comunicam por filas e SRAMs. O fetch lê instruções de tarefa da DRAM e as despacha; o compute executa núcleos microcodificados no núcleo GEMM (álgebra linear densa) ou na Tensor ALU (operações elemento a elemento: soma, ativação, normalização, pooling). [LIDO, seção 3.1] ([Moreau et al., arXiv 1807.04188](https://arxiv.org/pdf/1807.04188))
- ISA de dois níveis: instruções de tarefa LOAD, GEMM, ALU, STORE; GEMM e ALU invocam núcleos de micro-ops que não têm controle de fluxo e são envoltos em um laço duplo com índices afins para compactar o microcódigo. [LIDO, seção 3.1 e Fig. 4, 5] ([arXiv 1807.04188](https://arxiv.org/pdf/1807.04188))
- O runtime JIT gera os micro-núcleos em tempo de execução e gerencia a cache de micro-ops, trocando núcleos entre DRAM e SRAM, o que permite modelos cujo microcódigo não cabe de uma vez na SRAM. Operadores não suportados caem na CPU (execução heterogênea). [LIDO, seção 3.2] ([arXiv 1807.04188](https://arxiv.org/pdf/1807.04188))
- Parâmetros declarados no artigo: forma do intrínseco GEMM (por exemplo (1,32)x(32,32) contra (4,16)x(16,16)), larguras dos tipos de dados, número de unidades paralelas na ALU, **operações da ALU**, distribuição de BRAM entre buffers, banco de registradores e cache de micro-ops, estágios de pipeline do GEMM (11 a 20), frequência do PLL. O espaço tem "100s to 1000s" de projetos. [LIDO, Fig. 1 e seção 4.1] ([arXiv 1807.04188](https://arxiv.org/pdf/1807.04188))
- Dimensionamento a partir da carga: o artigo descreve exploração em etapas. Um modelo de recursos poda parametrizações inviáveis, os candidatos restantes passam por place and route, depois cada candidato recebe autotuning de escalonamento com XGBoost e a escolha final entre oito candidatos usa SuccessiveHalving sobre o tempo de inferência agregado da ResNet-18. É exploração por rede, uma rede por vez, e custa "several hours" por variante. [LIDO, seções 4.1 a 4.3] ([arXiv 1807.04188](https://arxiv.org/pdf/1807.04188))
- Resultados do artigo: Pynq-Z1 e Ultra96; VTA na Pynq-Z1 supera o Cortex-A9 em 3,0x, 4,4x, 5,3x e 2,1x (MobileNet, ResNet-18, ResNet-34, DCGAN). [LIDO, seção 5] ([arXiv 1807.04188](https://arxiv.org/pdf/1807.04188))
- Repositório: `hardware/chisel` (Scala/Chisel, com `Fetch.scala`, `Load.scala`, `Compute.scala`, `Store.scala`, `TensorGemm.scala`, `TensorAlu.scala`, `ISA.scala`, `IntelShell.scala`), `hardware/xilinx` (fontes HLS e scripts Vivado), `hardware/intel` (scripts Quartus), `hardware/intelfocl` (Intel FPGA SDK for OpenCL). [LIDO, clone] ([apache/tvm-vta](https://github.com/apache/tvm-vta))
- Configuração efetiva no repositório, `config/vta_config.json`: `TARGET`, `HW_VER`, `LOG_INP_WIDTH` (3), `LOG_WGT_WIDTH` (3), `LOG_ACC_WIDTH` (5), `LOG_BATCH` (0), `LOG_BLOCK` (4), `LOG_UOP_BUFF_SIZE` (15), `LOG_INP_BUFF_SIZE` (15), `LOG_WGT_BUFF_SIZE` (18), `LOG_ACC_BUFF_SIZE` (17). Há amostras para `pynq`, `ultra96`, `zcu104`, `de10nano`, `intelfocl`, `fsim` e `tsim`. A amostra da DE10-Nano usa os mesmos valores do padrão. [LIDO, clone] ([apache/tvm-vta/config](https://github.com/apache/tvm-vta/tree/main/config))
- Licença Apache-2.0; linguagem principal Scala; 376 estrelas; não arquivado. `pushed_at` 2024-04-10, mas o último commit em `main` é de **2022-01-27** ("Port to new Chisel stable release (3.5)"). [API] ([apache/tvm-vta](https://github.com/apache/tvm-vta))
- Árvore do TVM: `apache/tvm` tem o diretório `vta` na tag v0.18.0 (HTTP 200) e não tem em v0.19.0, v0.20.0 nem em `main` (HTTP 404). O `.gitmodules` da v0.18.0 ainda lista `3rdparty/vta-hw`; o de `main` não menciona VTA. [LIDO, verificação direta em 2026-12-03] ([tvm v0.18.0/vta](https://github.com/apache/tvm/tree/v0.18.0/vta), [tvm main](https://github.com/apache/tvm))
- Fórum do TVM: em 2024-11-14, tqchen escreveu "we plan to phase out the legacy VTA flow", dizendo que o componente "will remain available in past releases" e "is not actively maintained as of now". Em 2024-12-17 outro participante escreveu "VTA & micro is gone". [PÁGINA] ([Phasing out Legacy Components](https://discuss.tvm.apache.org/t/phasing-out-legacy-components/17703), [página 2](https://discuss.tvm.apache.org/t/phasing-out-legacy-components/17703?page=2))

### Inferências
- A remoção do VTA da árvore principal aconteceu entre novembro de 2024 e a tag v0.19.0. Deduzido do anúncio no fórum e da presença/ausência do diretório nas tags. Não localizei o PR.
- Os campos do `vta_config.json` cobrem só larguras, forma do GEMM e tamanhos de buffer. "ALU operations" como botão aparece na Fig. 1 do artigo, mas não como campo do JSON; deduzo que podar operações da ALU exigia editar o HLS/Chisel à mão. Não conferi no código.
- Dependência de fornecedor: a versão HLS depende de Vivado HLS; a OpenCL, do SDK da Intel. A versão Chisel gera Verilog genérico, mas os shells (`IntelShell.scala`, scripts Vivado) são por fornecedor. Deduzido da estrutura de diretórios.
- Como o suporte Relay foi retirado do TVM em 2025, o VTA hoje só funciona com TVM 0.18 ou anterior. Deduzido do fórum; não testei.

### Gaps
- Não li a documentação de hardware do VTA no site do TVM: a URL antiga (`/docs/v0.16.0/topics/vta/dev/hardware.html`) devolveu 404. As páginas existem nas versões arquivadas da documentação, a conferir.
- Números de LUT/BRAM/DSP por configuração não estão no texto que li (estão em figuras).
- Não verifiquei se a DE10-Nano usa o caminho Chisel ou HLS (de memória: Chisel com IntelShell).

## 2. NVDLA (Nvidia Deep Learning Accelerator)

### Takeaway
NVDLA é RTL Verilog configurado por um arquivo `.spec` de macros que liga e desliga blocos e fixa tamanhos; a escolha é manual, sem dimensionamento automático. O hardware não recebe commit desde agosto de 2019.

### Cited Findings
- Blocos: núcleo de convolução (CDMA, CBUF, CSC, CMAC, CACC), SDP (funções pontuais, lineares e por tabela), PDP (pooling), CDP (normalização local entre canais), RUBIK (remapeamento de layout), BDMA (cópia entre memórias). Interfaces: CSB (configuração, 16 bits de endereço, 32 de dados), DBBIF (AXI4, 32 a 512 bits), SRAMIF opcional. [PÁGINA] ([nvdla.org/hw/v1/hwarch.html](https://nvdla.org/hw/v1/hwarch.html))
- Parâmetros de dimensionamento citados na mesma página: Atomic-C (16 a 128), Atomic-K (4 a 16), vazão de SDP/PDP/CDP, número de bancos do CBUF (2 a 32), tamanho do banco (4 a 32 KB), lote máximo (1 a 32); seleção de recursos: tipo de dado, Winograd, lote, compressão esparsa, segundo barramento de memória, entrada de imagem, SDP/BDMA/Rubik. A página tem inconsistências internas nos exemplos (Atomic-C do exemplo pequeno aparece como 8 e como 16). [PÁGINA] ([nvdla.org/hw/v1/hwarch.html](https://nvdla.org/hw/v1/hwarch.html))
- O ramo `nvdlav1` (padrão) é a versão "non-configurable full-precision", fixa em 2048 MACs de 8 bits ou 1024 de 16 bits, declarada como ramo de sustentação sem novas funções. [PÁGINA] ([nvdla/hw](https://github.com/nvdla/hw))
- O ramo `master` (NVDLA v2, configurável) traz `spec/defs/` com `nv_small.spec`, `nv_small_256.spec`, `nv_small_256_full.spec`, `nv_medium_512.spec`, `nv_medium_1024_full.spec`, `nv_large.spec`. [LIDO, clone] ([nvdla/hw master, spec/defs](https://github.com/nvdla/hw/tree/master/spec/defs))
- `nv_small.spec`: INT8 para dados e pesos; `WINOGRAD_DISABLE`, `BATCH_DISABLE`, `SECONDARY_MEMIF_DISABLE`, `SDP_LUT_DISABLE`, `SDP_EW_DISABLE`, `BDMA_DISABLE`, `RUBIK_DISABLE`; `PDP_ENABLE`, `CDP_ENABLE`; `MAC_ATOMIC_C_SIZE_8`, `MAC_ATOMIC_K_SIZE_8` (64 MACs); CBUF com 32 bancos, largura 8, profundidade 512; memória primária de 64 bits. [LIDO, clone] ([nv_small.spec](https://github.com/nvdla/hw/blob/master/spec/defs/nv_small.spec))
- `nv_large.spec`: também INT8 nesse arquivo; `SECONDARY_MEMIF_ENABLE`, `SDP_LUT_ENABLE`, `SDP_EW_ENABLE`; `MAC_ATOMIC_C_SIZE_64`, `MAC_ATOMIC_K_SIZE_32` (2048 MACs); `MAX_BATCH_SIZE_32`; memórias de 256 bits; Winograd, compressão, BDMA e Rubik desabilitados. [LIDO, clone] ([nv_large.spec](https://github.com/nvdla/hw/blob/master/spec/defs/nv_large.spec))
- O repositório inclui `vmod/` (Verilog), `cmod/` (modelo C), `syn/` (scripts de síntese de exemplo), `perf/` (planilha estimadora de desempenho), `vmod/rams/` (modelos comportamentais de RAM). Licença própria, "NVIDIA Open NVDLA License and Agreement v1.0". [LIDO, clone] ([nvdla/hw README](https://github.com/nvdla/hw/blob/master/README.md))
- Manutenção: último commit em `master` 2019-08-13; em `nvdlav1` 2018-04-19; `pushed_at` 2022-03-02; 204 issues abertas; não arquivado. [API] ([nvdla/hw](https://github.com/nvdla/hw))

### Inferências
- NVDLA é programado por registradores (CSB) escritos por um driver na CPU, camada a camada, e não por um fluxo de instruções buscado pelo próprio acelerador. Deduzido da descrição das interfaces; isso o coloca mais perto de um coprocessador configurável do que de um NPU com ISA.
- Podar o que as redes não usam é possível (macros `*_DISABLE`), mas é decisão do integrador; não há ferramenta no repositório que leia redes e emita o `.spec`. Deduzido da ausência de tal ferramenta na listagem de diretórios; não vasculhei `tools/` a fundo.
- O RTL é Verilog sem IP de fornecedor de FPGA, mas as RAMs são modelos comportamentais pensados para ASIC e precisam ser trocadas por BRAM inferível num porte para FPGA. Deduzido de `vmod/rams/` e de [MEMÓRIA].

### Gaps
- Portes para FPGA: não obtive fonte primária nesta pesquisa. De [MEMÓRIA], há portes de terceiros do `nv_small` para ZCU102/ZCU104 e uso na plataforma ESP (Columbia) e em SoCs RISC-V; o `nv_full` não cabe em FPGAs de borda. Conferir antes de citar.
- A página do ambiente v2 (`nvdla.org/hw/v2/environment.html`) devolveu 404; dependências exatas do `tmake` (Java, Perl, Python, VCS/Verilator) não conferidas.
- Estado do compilador/runtime de software (`nvdla/sw`) não verificado.

## 3. Gemmini (UC Berkeley)

### Takeaway
Gemmini é um gerador Chisel de aceleradores de matriz sistólica acoplados por RoCC a um núcleo RISC-V (Rocket ou BOOM); é programado por instruções RISC-V customizadas e é o único da lista com manutenção ativa em 2026. O alvo é ASIC; FPGA aparece como plataforma de simulação (FireSim).

### Cited Findings
- "Gemmini is implemented as a RoCC accelerator with non-standard RISC-V custom instructions"; escrito em Chisel, parte do Chipyard. O gerador também emite um cabeçalho C (`gemmini_params.h`) a partir dos parâmetros. [PÁGINA] ([ucb-bar/gemmini](https://github.com/ucb-bar/gemmini))
- Datapath: matriz sistólica em dois níveis (tiles combinacionais, registradores de pipeline entre tiles), fluxos output-stationary e weight-stationary selecionáveis em execução ou fixados na elaboração; scratchpad de SRAMs em bancos; acumulador com escala e ativação (ReLU, ReLU6) no caminho de leitura; dois DMAs com TLB; controladores Load, Store e Execute desacoplados com ROB para detectar dependências; FSMs `LoopMatmul` e `LoopConv` que desdobram multiplicações e convoluções grandes. [PÁGINA] ([ucb-bar/gemmini](https://github.com/ucb-bar/gemmini))
- Parâmetros: `tileRows`, `tileColumns`, `meshRows`, `meshColumns`, `dataflow`, `sp_banks`, `sp_capacity`, `acc_capacity`, `inputType`, `outputType`, `accType`, `pe_latency`, tamanhos de fila e do ROB, `dma_maxbytes`, `dma_buswidth`, `mem_pipeline`, argumentos de escala no `mvin`. [PÁGINA] ([ucb-bar/gemmini](https://github.com/ucb-bar/gemmini))
- Comandos: `mvin`, `mvin2`, `mvin3`, `mvout`, `config_ex`, `config_mvin`, `config_mvout`, `config_norm`, `flush`, `matmul.preload`, `matmul.compute.preloaded`, `matmul.compute.accumulated`, e os laços `gemmini_loop_ws` e `gemmini_loop_conv_ws`. Software: biblioteca C `gemmini.h` e porte do ONNX Runtime (`onnxruntime-riscv`). [PÁGINA] ([ucb-bar/gemmini](https://github.com/ucb-bar/gemmini))
- O artigo descreve Gemmini como gerador de "a wide design-space of efficient ASIC accelerators from a flexible architectural template" e avalia com FireSim e fluxos comerciais de síntese ASIC. [LIDO, resumo e seção de avaliação] ([Genc et al., arXiv 1911.09925](https://arxiv.org/pdf/1911.09925))
- Manutenção: último commit em `master` 2026-11-10 ("bump gemmini-rocc-tests"); `pushed_at` 2026-12-03; 1612 estrelas; 134 issues abertas. [API] ([ucb-bar/gemmini](https://github.com/ucb-bar/gemmini))

### Inferências
- O programa é código C/RISC-V comum com instruções customizadas; o "compilador" é o runtime ONNX ou código escrito à mão, e o custo mínimo em FPGA inclui um núcleo Rocket com MMU. Deduzido do README. Isso o torna inadequado como motor mínimo de latência fixa.
- Não há dimensionamento automático a partir de redes: o README descreve exploração manual de parâmetros.

### Gaps
- Uso em FPGA como alvo final (não como simulador): o README lido não cita placa. De [MEMÓRIA], o Chipyard tem fluxos de prototipagem para VCU118 e Arty que podem incluir Gemmini; não conferido.
- Números de área em FPGA não encontrados.

## 4. Angel-Eye e a relação com o Xilinx DPU

### Takeaway
Angel-Eye é um acelerador de CNN parametrizado e configurável em execução por três tipos de instrução (LOAD, SAVE, CALC), com compilador e quantização próprios, de autores da Tsinghua e da DeePhi. A ligação com o DPU da Xilinx é apoiada por fontes secundárias (aquisição da DeePhi em julho de 2018, DNNVM declarando hardware estendido do Angel-Eye), não por documento da Xilinx que eu tenha lido.

### Cited Findings
- Contribuições declaradas: quantização por camada em ponto fixo dinâmico, "a parameterized and run-time configurable hardware architecture", e um compilador que mapeia o modelo no hardware. [LIDO, seção I] ([Guo et al., TCAD 2018, cópia aberta](https://people.eecs.berkeley.edu/~alanmi/publications/other/tcad18_angeleye.pdf))
- "The calculation of CNN is described with three kinds of instructions: 1) LOAD; 2) SAVE; and 3) CALC"; cada instrução tem 128 ou 192 bits e inclui um código de dependência entre instruções que permite paralelizar tipos diferentes. [LIDO, seção V-B] ([TCAD 2018](https://people.eecs.berkeley.edu/~alanmi/publications/other/tcad18_angeleye.pdf))
- Datapath: matriz de PEs com três níveis de paralelismo (núcleo, canal de entrada, canal de saída); convolvedor fixo 3x3 com line buffer; núcleos 1x1 são preenchidos até 3x3 e núcleos maiores são cobertos por vários 3x3. [LIDO, seção V-B] ([TCAD 2018](https://people.eecs.berkeley.edu/~alanmi/publications/other/tcad18_angeleye.pdf))
- Plataformas: Zynq XC7Z045 e XC7Z020. Três autores são da "Deephi Technology Company Ltd.". [LIDO, resumo e rodapé] ([TCAD 2018](https://people.eecs.berkeley.edu/~alanmi/publications/other/tcad18_angeleye.pdf))
- A Xilinx anunciou a compra da DeePhi em 17 de julho de 2018. [TRECHO] ([AnandTech](https://www.anandtech.com/show/13098))
- O artigo DNNVM afirma que seu hardware foi estendido do Angel-Eye e usa ISA própria. [TRECHO] ([arXiv 1902.07463](https://arxiv.org/pdf/1902.07463.pdf))
- Documentação Vitis AI 3.5: "DPU is a micro-coded processor with its Instruction Set Architecture. Each DPU architecture has its own instruction set", e o compilador gera um `.xmodel` por rede. Variantes: DPUCZDX8G (Zynq UltraScale+ e Kria K26), DPUCVDX8G e DPUCVDX8H (Versal AI Core), DPUCV2DX8G (Versal AI Edge/Core, Alveo V70). O IP não está no catálogo do Vivado; vem como design de referência e repositório de IP. [PÁGINA] ([Vitis AI 3.5, DPU IP Details](https://xilinx.github.io/Vitis-AI/3.5/html/docs/workflow-system-integration))

### Inferências
- Linha Angel-Eye, Aristotle (DeePhi), DPU (Xilinx): deduzida da coautoria DeePhi no artigo, da aquisição e do DNNVM. Nenhuma fonte lida diz isso com essas palavras.
- O DPU é fechado (RTL cifrado) e só para dispositivos AMD/Xilinx: [MEMÓRIA], coerente com a página lida, que não oferece fonte.

### Gaps
- Não li as tabelas de recursos do Angel-Eye nem a lista exata de parâmetros de síntese.
- Linguagem do RTL do Angel-Eye não confirmada no texto (de memória: Verilog).
- Configurabilidade do DPUCZDX8G (B512 a B4096, opções de ReLU, depthwise, softmax) está no PG338, não lido.
- Estado do Vitis AI em 2026 não verificado.

## 5. Tensil

### Takeaway
Tensil gera, em Chisel, uma unidade (TCU) definida por um arquivo de arquitetura JSON (`.tarch`) de onze campos, que o compilador e o gerador de RTL leem; o conjunto de instruções é fixo em seis opcodes. O projeto está morto: último commit em agosto de 2022, repositório arquivado em 26 de outubro de 2025, domínio da documentação redirecionando para um site sem relação.

### Cited Findings
- Fluxo: `tensil compile -a <arch>.tarch -m <modelo ONNX ou grafo TF congelado>` gera `.tmodel`; `tensil emulate` roda emulador bit-exato; `tensil rtl` gera Verilog; o usuário monta o projeto no Vivado e roda pelo driver PYNQ (`drivers/tcu_pynq`). [PÁGINA] ([tensil-ai/tensil README](https://github.com/tensil-ai/tensil))
- `arch/pynqz1.tarch`: `data_type` "FP16BP8", `array_size` 8, `dram0_depth` 1048576, `dram1_depth` 1048576, `local_depth` 8192, `accumulator_depth` 2048, `simd_registers_depth` 1, `stride0_depth` 8, `stride1_depth` 8, `number_of_threads` 1, `thread_queue_depth` 8. `arch/zcu104.tarch` muda `array_size` para 32, DRAMs para 2097152, `local_depth` 16384, `accumulator_depth` 4096. [LIDO, clone] ([tensil/arch](https://github.com/tensil-ai/tensil/tree/main/arch))
- Arquivos de arquitetura fornecidos: `artya7100t`, `cmoda7`, `pynqz1`, `ultra96v2`, `zcu104`, `zcu104_uram`. [LIDO, clone] ([tensil/arch](https://github.com/tensil-ai/tensil/tree/main/arch))
- Opcodes (iguais no compilador e no RTL): `NoOp` 0x0, `MatMul` 0x1, `DataMove` 0x2, `LoadWeights` 0x3, `SIMD` 0x4, `Configure` 0x7. [LIDO, clone] ([rtl/.../tcu/instruction/Opcode.scala](https://github.com/tensil-ai/tensil/blob/main/rtl/src/main/scala/tensil/tcu/instruction/Opcode.scala))
- Linguagem e dependências: `build.sc` (mill) declara `chisel3:3.5.3`. As memórias têm cinco implementações selecionáveis: `RegisterBank`, `ChiselSyncReadMem`, `BlockRAM`, `XilinxURAMMacro`, `XilinxBRAMMacro`. [LIDO, clone] ([MemoryImplementation.scala](https://github.com/tensil-ai/tensil/blob/main/rtl/src/main/scala/tensil/mem/MemoryImplementation.scala))
- Licença Apache-2.0, "Copyright 2019-2022 Tensil AI Company". [LIDO, clone] ([LICENSE](https://github.com/tensil-ai/tensil/blob/main/LICENSE))
- Estado: "This repository was archived by the owner on Oct 26, 2025. It is now read-only." Último commit em `main` 2022-08-17; `pushed_at` 2024-03-24; 399 estrelas. [PÁGINA e API] ([tensil-ai/tensil](https://github.com/tensil-ai/tensil))
- Em 2026-12-03, `https://www.tensil.ai/docs/reference/hardware/` responde 308 para um domínio sem relação com o projeto. [LIDO, verificação direta] ([tensil.ai](https://www.tensil.ai/docs/reference/hardware/))

### Inferências
- O que se configura é tamanho (largura do vetor, profundidades de memória, tipo de ponto fixo, threads), não o repertório de operações: os seis opcodes existem em qualquer `.tarch`. Deduzido de `Opcode.scala` não depender da arquitetura; não li o gerador inteiro para ver se alguma sub-operação SIMD é podada.
- "FP16BP8" é ponto fixo de 16 bits com 8 fracionários. Deduzido do nome e de [MEMÓRIA] da documentação.
- O núcleo é Verilog gerado por Chisel e pode usar memória inferida (`ChiselSyncReadMem`, `BlockRAM`), portanto não é preso a IP da Xilinx; na prática todos os alvos, o driver e os tutoriais são Xilinx. Deduzido do enum de memórias e do README.
- A empresa encerrou atividades: deduzido do copyright até 2022, do arquivamento e do domínio perdido. Não achei anúncio. Um agregador (CB Insights) ainda a lista como "Alive", dado provavelmente desatualizado [TRECHO].

### Gaps
- Documentação de referência (formato das instruções, layout das memórias, unidade SIMD) inacessível no site; pode existir no Wayback Machine ou no histórico do repositório.
- Não há função de dimensionamento automático documentada no README; não confirmei a ausência no código.

## 6. MathWorks Deep Learning HDL Toolbox

### Takeaway
É o caso comercial mais explícito de processador dimensionado pela rede: `dlhdl.ProcessorConfig` descreve um processador com três módulos (conv, fc, custom) e blocos opcionais, e `optimizeConfigurationForNetwork` ajusta essa configuração para uma rede, ligando e desligando blocos e redimensionando memórias. O alvo "Generic Deep Learning Processor" e a opção `UseVendorLibrary` existem, mas a geração depende de HDL Coder e as placas com bitstream pronto são ZCU102, ZC706 e Arria 10 SoC; Cyclone V não consta.

### Cited Findings
- Arquitetura do IP: memória DDR externa com entradas, pesos e saídas; três interfaces AXI4 master; árbitro de acesso à memória; kernel de convolução e kernel FC, ambos descritos como genéricos por suportarem tensores de vários tamanhos; kernel custom para camadas registradas (soma, multiplicação, resize2d); escalonador de nível superior que distribui instruções aos kernels; profiler. [PÁGINA, R2026b] ([Deep Learning Processor Architecture](https://www.mathworks.com/help/deep-learning-hdl/ug/deep-learning-processor-architecture.html))
- A mesma página chama o IP de "a target-independent generic deep learning processor IP core that you can deploy to any custom platform". [PÁGINA] ([Deep Learning Processor Architecture](https://www.mathworks.com/help/deep-learning-hdl/ug/deep-learning-processor-architecture.html))
- "The DL processor IP core is generated using the HDL Coder IP core generation workflow"; é um IP AXI padrão, com AXI slave para programação e AXI masters para memória; a toolbox não automatiza o lado PS/soft core. [PÁGINA] ([Deep Learning Processor IP Core](https://www.mathworks.com/help/deep-learning-hdl/ug/deep-learning-processor-ip-core.html))
- `dlhdl.ProcessorConfig`, propriedades de sistema: `TargetPlatform` ("Generic Deep Learning Processor", "Intel Arria 10 SoC development kit", "Xilinx Zynq ZC706 evaluation kit", "Xilinx Kintex-Ultrascale KCU105 evaluation board", padrão ZCU102); `SynthesisTool` ("Xilinx Vivado", "Altera Quartus II", "Xilinx ISE"); `SynthesisToolChipFamily` (Artix7, Kintex7, Kintex UltraScale+, Spartan7, Virtex7, Virtex UltraScale+, Zynq, Zynq UltraScale+, Arria 10, Arria V GZ, Cyclone 10 GX, Stratix 10, Stratix V); `TargetFrequency` (padrão 200 MHz); `ProcessorDataType` ("single" ou "int8"); `UseVendorLibrary` ("on"/"off", obrigatoriamente "off" com int8); `RAMDirective`. [PÁGINA, R2026b] ([dlhdl.ProcessorConfig](https://www.mathworks.com/help/deep-learning-hdl/ref/dlhdl.processorconfig-class.html))
- Módulo conv: `ModuleGeneration`, `LRNBlockGeneration`, `SegmentationBlockGeneration`, `GELUBlockGeneration`, `ConvThreadNumber` (4 a 256, quadrados perfeitos; 81 ou mais só em int8), `InputMemorySize`, `OutputMemorySize` (padrão [227 227 3]), `FeatureSizeLimit` (2048). Módulo fc: `ModuleGeneration`, `SoftmaxBlockGeneration`, `GELUBlockGeneration`, `FCThreadNumber` (2 a 64), memórias (25088 e 4096). Módulo custom: `ModuleGeneration` e chaves por camada (Addition, Multiplication, MishLayer, Resize2D, Sigmoid, SwishLayer, TanhLayer). [PÁGINA] ([dlhdl.ProcessorConfig](https://www.mathworks.com/help/deep-learning-hdl/ref/dlhdl.processorconfig-class.html))
- Métodos: `optimizeConfigurationForNetwork`, `estimatePerformance`, `estimateResources`, `getModuleProperty`, `setModuleProperty`, `registerCustomLayer`, `openCustomLayerModel`, `verifyCustomLayerModel`, `buildCalibrationBitstream`, `deployCalibrationBitstream`. [PÁGINA] ([dlhdl.ProcessorConfig](https://www.mathworks.com/help/deep-learning-hdl/ref/dlhdl.processorconfig-class.html))
- `optimizeConfigurationForNetwork(processorConfigObject, network)`: recebe **uma** rede (SeriesNetwork, DAGNetwork ou dlnetwork) e devolve a configuração ajustada; opção `FramesPerSecond` define meta de vazão. Introduzido na R2021b; `FramesPerSecond` na R2022b. [PÁGINA, R2026b] ([optimizeConfigurationForNetwork](https://www.mathworks.com/help/deep-learning-hdl/ref/dlhdl.processorconfig.optimizeconfigurationfornetwork.html))
- Exemplo MobileNetV2 na página: conv `SegmentationBlockGeneration` de on para off, `InputMemorySize` de [227 227 3] para [224 224 3], `FeatureSizeLimit` de 2048 para 1280; fc `SoftmaxBlockGeneration` de off para on, `InputMemorySize` de 25088 para 1280, `OutputMemorySize` de 4096 para 1000. Exemplo ResNet-18 com meta de 10 quadros/s: `FCThreadNumber` de 4 para 8, latência do último quadro de 21627113 para 19640680 ciclos a 200 MHz. [PÁGINA] ([optimizeConfigurationForNetwork](https://www.mathworks.com/help/deep-learning-hdl/ref/dlhdl.processorconfig.optimizeconfigurationfornetwork.html))
- Limitações declaradas: memórias do conv só são reduzidas se a maior ativação for menor que 227x227x3; não há tile cutting na FC; o módulo custom não é modificado. [PÁGINA] ([optimizeConfigurationForNetwork](https://www.mathworks.com/help/deep-learning-hdl/ref/dlhdl.processorconfig.optimizeconfigurationfornetwork.html))
- Placas suportadas (R2026b): "Xilinx Zynq-7000 ZC706", "Intel Arria 10 SoC up to Revision C", "Xilinx Zynq UltraScale+ MPSoC ZCU102" e "Custom boards". Ferramentas testadas: Vivado 2025.1 e Quartus Prime Standard 22.1.1. Redes LSTM e GRU só em `single`. [PÁGINA] ([Supported Networks, Boards, and Tools](https://www.mathworks.com/help/deep-learning-hdl/ug/supported-network-boards-and-tools.html))
- Cyclone V: um usuário relata não haver opção de Cyclone V na toolbox e recebe a sugestão do alvo genérico com definição de placa custom. É relato de fórum. [TRECHO] ([MATLAB Answers 2177121](https://uk.mathworks.com/matlabcentral/answers/2177121-deep-learning-hdl-toolbox-with-cyclonev-soc-board))

### Inferências
- A otimização é por rede única, não por conjunto. Deduzido da assinatura da função. Para um conjunto seria preciso chamar por rede e unir as configurações à mão.
- O que é podado são blocos e camadas opcionais (LRN, segmentação, softmax, GELU, camadas custom, módulos inteiros via `ModuleGeneration`) e tamanhos de memória, não um conjunto de instruções exposto. Deduzido da lista de propriedades.
- Com `UseVendorLibrary` off e `TargetPlatform` genérico, o HDL gerado pelo HDL Coder tende a ser portável (HDL Coder gera VHDL/Verilog sintetizável), mas `SynthesisTool` só lista Vivado, ISE e Quartus, e a lista de famílias não tem Cyclone V, MAX 10, Lattice nem Microchip. Deduzido das propriedades; não testado.
- Produto proprietário, exige licenças MATLAB, Deep Learning Toolbox e HDL Coder. [MEMÓRIA] mais a página do IP core.

### Gaps
- Suporte a convolução 1D não confirmado (a página "Supported Layers" não foi lida).
- Formato das instruções que o `compile` gera não é documentado nas páginas lidas.
- Recursos mínimos do processador (LUT/DSP/BRAM) para uma configuração enxuta não levantados; o exemplo ResNet-18 em ZCU102 ocupa 86% das LUTs.

## 7. Microsoft Project Brainwave

### Takeaway
O NPU do Brainwave é um processador vetorial de fio único com 15 instruções encadeadas, emitidas por um núcleo escalar, cujo microarquitetura é "synthesis specialized" por modelo: dimensão nativa, número de pistas, tiles de multiplicação matriz-vetor, tamanho do banco de matrizes e precisão são escolhidos na síntese. O artigo compara a latência com uma máquina de fluxo de dados ideal (SDM), o que dá uma medida direta do custo do overlay.

### Cited Findings
- ISA (Tabela II): `v_rd`, `v_wr`, `m_rd`, `m_wr`, `mv_mul`, `vv_add`, `vv_a_sub_b`, `vv_b_sub_a`, `vv_max`, `vv_mul`, `v_relu`, `v_sigm`, `v_tanh`, `s_wr`, `end_chain`. Operandos implícitos encadeados: a saída de uma instrução é a entrada da próxima ("explicit instruction chaining"). [LIDO, seção IV-C] ([Fowers et al., ISCA 2018](https://www.microsoft.com/en-us/research/uploads/prod/2018/06/ISCA18-Brainwave-CameraReady.pdf))
- "The BW NPU matrix/vector datapath is implemented as a coprocessor, using a conventional scalar core to issue BW NPU instructions to the datapath via an instruction queue"; o núcleo escalar dá o controle de fluxo, inclusive dependente da entrada. [LIDO, seção IV] ([ISCA 2018](https://www.microsoft.com/en-us/research/uploads/prod/2018/06/ISCA18-Brainwave-CameraReady.pdf))
- Uma instrução pode despachar mais de 7 milhões de operações. [LIDO, resumo] ([ISCA 2018](https://www.microsoft.com/en-us/research/uploads/prod/2018/06/ISCA18-Brainwave-CameraReady.pdf))
- Especialização: "soft BW processors targeting FPGAs can be synthesis-specialized to particular models". Parâmetros: (1) alinhar a dimensão nativa do vetor às dimensões do modelo para reduzir preenchimento, (2) largura das pistas, (3) número de tiles de multiplicação. Precisão: ponto flutuante em bloco com expoente de 5 bits compartilhado por vetor nativo e mantissas de 2 a 5 bits; operações secundárias em float16. [LIDO, seção VI] ([ISCA 2018](https://www.microsoft.com/en-us/research/uploads/prod/2018/06/ISCA18-Brainwave-CameraReady.pdf))
- Instâncias (Tabela III): BW_S5 em Stratix V D5, 6 tiles, 10 pistas, dimensão nativa 100, 2 MFUs, 149641 ALMs (87%), 200 MHz; BW_A10 em Arria 10 1150, 8 tiles, 16 pistas, dimensão 128, 216602 ALMs (51%), DSPs 100%, 300 MHz; BW_S10 em Stratix 10 280, 6 tiles, 40 pistas, dimensão 400, 845719 ALMs (91%), 250 MHz, 48 TFLOPS de pico. Resultados pós-fit do Quartus. [LIDO, Tabela III] ([ISCA 2018](https://www.microsoft.com/en-us/research/uploads/prod/2018/06/ISCA18-Brainwave-CameraReady.pdf))
- Latência contra SDM ("ideal dataflow machine") no DeepBench, lote 1 (Tabela V): GRU h=2816 t=750, SDM 1,581 ms e BW 1,987 ms; GRU h=2048 t=375, 0,438 e 0,954 ms; GRU h=1024 t=1500, 0,558 e 3,792 ms; GRU h=512 t=1, 0,00017 e 0,013 ms; LSTM h=2048 t=25, 0,037 e 0,074 ms. A utilização efetiva cai de 74,8% (h=2816) para 0,5% (h=512). [LIDO, Tabela V] ([ISCA 2018](https://www.microsoft.com/en-us/research/uploads/prod/2018/06/ISCA18-Brainwave-CameraReady.pdf))

### Inferências
- A especialização do Brainwave ajusta dimensões e precisão; o artigo não descreve remoção automática de instruções não usadas pelo modelo. Deduzido da seção VI, que lista só parâmetros de datapath.
- A razão BW/SDM cresce quando o modelo encolhe: 1,26x em h=2816, 2,2x em h=2048, 6,8x em h=1024 e cerca de 76x em h=512 com um passo. Calculado por mim a partir da Tabela V. Para redes pequenas, o custo fixo de controle e de preenchimento até a dimensão nativa domina.
- O SDM é um modelo analítico, não um circuito sintetizado; a comparação é contra um limite ideal. Deduzido do texto ("comparison with an ideal dataflow machine"); a definição exata do SDM está numa seção que não reli por inteiro.
- O Brainwave não é aberto nem distribuído como IP; só Intel Stratix/Arria. Deduzido da ausência de qualquer liberação no artigo e de [MEMÓRIA].

### Gaps
- Linguagem do RTL e o núcleo escalar usado não aparecem nos trechos que li.
- Não li a definição formal do SDM (seção VII-B) palavra por palavra.

## 8. Outros overlays: Intel DLA / FPGA AI Suite, OPU, Light-OPU, DNNWeaver v2, NPE, cgra4ml, CFU Playground

### Takeaway
O Intel DLA é o artigo que mais se aproxima de "overlay podado pela rede": o interconector Xbar e os kernels auxiliares são criados a partir da descrição da rede e kernels não usados (LRN no SqueezeNet) são removidos. O sucessor comercial, FPGA AI Suite, anuncia parametrização do IP ajustada a um modelo ou conjunto de modelos, mas só vi isso em resumo de busca. Entre os abertos e vivos em 2026, cgra4ml (SystemVerilog, sem dependência de fornecedor, voltado a computação científica) e CFU Playground (RISC-V com unidade de função custom) são os relevantes.

### Cited Findings
**Intel DLA (Abdelfattah et al., FPL 2018)**
- "we introduce an overlay targeted for deep neural network inference with only ~1% overhead to support the control and reprogramming logic using a lightweight very-long instruction word (VLIW) network". A rede VLIW tem 8 bits de largura e custa cerca de 3000 LUTs, perto de 1% de um Arria 10 1150 (Tabela I, DLA com 10 kernels a 450 MHz). [LIDO, resumo e seção II-A] ([arXiv 1807.06434](https://arxiv.org/pdf/1807.06434))
- Separação entre parâmetros de compilação e de execução: "you can tune the architecture for performance at compile time, and program the overlay at runtime to accelerate different NNs". [LIDO, seção I] ([arXiv 1807.06434](https://arxiv.org/pdf/1807.06434))
- Poda por rede: "the Xbar is actually a custom interconnect built around exactly what is needed to connect the auxiliary kernels. For example, the SqueezeNet graph has no local response normalization (LRN) layers, so we can remove that kernel completely. From a prototxt architecture description, the Xbar (including width adaptation) is automatically created to connect auxiliary kernels." Adaptadores de largura reduzem a vazão de kernels pouco usados para poupar lógica. [LIDO, seção II-B] ([arXiv 1807.06434](https://arxiv.org/pdf/1807.06434))
- Vetorização (Q_VEC, P_VEC, C_VEC, K_VEC) escolhida conforme as dimensões das camadas da rede; a Fig. 3 mostra que o melhor equilíbrio entre P_VEC e K_VEC muda com a topologia. [LIDO, seção II-C] ([arXiv 1807.06434](https://arxiv.org/pdf/1807.06434))
- Resultado: cerca de 900 quadros/s no GoogLeNet em Arria 10 1150 após otimizações (base 469). Implementado com OpenCL da Intel. [LIDO, seções I e VI] ([arXiv 1807.06434](https://arxiv.org/pdf/1807.06434))
- FPGA AI Suite: o compilador `dla_compiler` também gera arquiteturas; o IP é definido por um arquivo `.arch`; `dla_create_ip` lê um ou mais `.arch`. O guia descreve o papel como produzir uma parametrização do IP ajustada a um modelo ou conjunto de modelos dentro de um orçamento de recursos. [TRECHO, páginas da Intel devolveram redirecionamento] ([FPGA AI Suite Getting Started Guide](https://www.intel.com/content/www/us/en/docs/programmable/768970/2025-1/components.html), [Handbook 2025-3](https://www.intel.com/content/www/us/en/docs/programmable/863373/2025-3/the.html))

**cgra4ml (Abarajithan et al., ACM TRETS, março de 2026)**
- "an open-source, modular framework that generates parameterizable CGRA accelerators in synthesizable SystemVerilog RTL"; API em Python sobre QKeras, runtime em C gerado automaticamente, scripts TCL; interfaces AXI e DMAs abertos para "vendor-agnostic FPGA and ASIC design flows". Repositório github.com/KastnerRG/cgra4ml. [LIDO, resumo e seção 1] ([arXiv 2408.15561](https://arxiv.org/pdf/2408.15561))
- Um único motor é reutilizado em todas as camadas; parâmetros estáticos (linhas R e colunas C de PEs, larguras de bits, cache de pesos, profundidades das RAMs em ping-pong) e parâmetros de execução por camada. "any model can be run on any specification, the hardware parameters can be optimized for specific" modelos; a escolha de R e C é feita pelo usuário com regras (por exemplo C múltiplo de 3 e 4 para ResNets, R divisor comum das alturas das camadas). [LIDO, seções 4 e 6.1] ([arXiv 2408.15561](https://arxiv.org/pdf/2408.15561))
- Operações pontuais leves rodam na CPU; "over 50% of the execution time is spent on CPU operations" em alguns casos. [LIDO, seção 6.2] ([arXiv 2408.15561](https://arxiv.org/pdf/2408.15561))
- Alvos testados: ZCU104, Pynq-Z2, fluxo ASIC Cadence/Synopsys; integração com Zynq, NanoSoC e Ibex. [LIDO, seções 5 e 6] ([arXiv 2408.15561](https://arxiv.org/pdf/2408.15561))

**NPE (Khan et al., FPGA 2021)**
- Overlay para BERT: unidade de controle de instruções (ICU), unidades de leitura e escrita de memória, unidade de multiplicação matricial (MMU, herdada do OPU, 128 PEs com 16 MACs cada, 2048 multiplicadores) e unidade vetorial não linear (NVU) com banco de registradores vetoriais, unidade de cálculo vetorial e escalar e controlador de microprograma. Não linearidades (softmax, layer norm, GELU) por aproximação polinomial por partes em vez de blocos dedicados. [LIDO, seções 4 a 6] ([arXiv 2104.06535](https://arxiv.org/pdf/2104.06535))
- A NVU é escalável por largura do banco vetorial (NVU-256, 512, 1024, 2048); em Zynq Z-7100, VCU+SCU ocupam 10328 LUTs na NVU-256 e 19549 na NVU-512. [LIDO, Tabela 5] ([arXiv 2104.06535](https://arxiv.org/pdf/2104.06535))

**OPU e Light-OPU (UCLA)**
- OPU decompõe a convolução em "convolution-flattening" e produto interno para tratar núcleos de tamanhos diferentes com os mesmos módulos; o compilador faz fusão de operações, fatiamento da rede e otimização de vazão. [TRECHO] ([resumo via Semantic Scholar/Medium](https://medium.com/vlsi-for-neural-networks-and-artificial-intelligen/opu-an-fpga-based-overlay-processor-for-convolutional-neural-networks-97172639972a))
- Light-OPU (FPGA 2020) adapta o OPU a convoluções leves; relata latência 5,5x melhor que Jetson TX2 em sete redes leves. [TRECHO] ([Semantic Scholar](https://www.semanticscholar.org/paper/Light-OPU:-An-FPGA-based-Overlay-Processor-for-Yu-Zhao/20e5b59bcf567d881a00c4b87461b2493c2cc098))
- Trabalho posterior do mesmo grupo (dual-core heterogêneo) gera "hardware code and instructions" a partir da alocação de PEs escolhida por um modelo de latência e de recursos para um conjunto de CNNs, usando DSP48E1 decomposto em dois multiplicadores de 8 bits. [LIDO, parcial] ([arXiv 2110.01103](https://arxiv.org/pdf/2110.01103))

**DNNWeaver v2**
- "an open-source framework for accelerating Deep Neural Networks (DNNs) on FPGAs"; exige Vivado 2018.2; licença Apache-2.0. Último commit 2019-04-22. [PÁGINA e API] ([hsharma35/dnnweaver2](https://github.com/hsharma35/dnnweaver2))

**CFU Playground (Google)**
- Soft core VexRiscv em SoC LiteX com uma Custom Function Unit acessada por instruções RISC-V customizadas (campos funct7/funct3); roda TensorFlow Lite for Microcontrollers; a CFU pode ser escrita em Verilog, Amaranth e outras HDLs; toolchain aberta (F4PGA/SymbiFlow) ou do fornecedor. [LIDO, seções 1 a 3] ([Prakash et al., arXiv 2201.01863](https://arxiv.org/pdf/2201.01863))
- Placas testadas vão de Arty A7-100T (101440 LUTs) a Fomu com iCE40UP5k (5280 LUTs, 12 MHz); suporta Xilinx 7 e Lattice iCE40, ECP5, CrossLink. Ganhos relatados de 55x (convolução do MobileNetV2) e 75x (Keyword Spotting) sobre o soft core sem aceleração, obtidos com semanas de trabalho manual. [LIDO, resumo e Tabela II] ([arXiv 2201.01863](https://arxiv.org/pdf/2201.01863))
- Manutenção: último commit 2026-02-26 (refatoração de GitHub Actions); 574 estrelas. [API] ([google/CFU-Playground](https://github.com/google/CFU-Playground))

### Inferências
- No DLA, a poda é de kernels auxiliares e de largura de vetorização; o formato VLIW se ajusta ao conjunto de kernels presentes. É o análogo mais próximo de um ASIP que achei em overlay de motor único, mas o artigo mostra o mecanismo para uma rede por vez e não descreve união automática sobre uma família.
- cgra4ml não tem dimensionador automático: R, C e larguras são escolhidos pelo usuário. Deduzido da seção 6.1, que dá regras práticas em vez de um algoritmo.
- No CFU Playground a especialização por modelo é manual: o usuário perfila e escreve a CFU. Deduzido do artigo, que mede o esforço em semanas de engenheiro. A manutenção de 2026 é de infraestrutura, não de funções novas (deduzido do único commit visto).
- NPE e OPU não têm RTL aberto conhecido: [MEMÓRIA]; a página OpenOPU (eda.ee.ucla.edu/openOPU.html) não respondeu.

### Gaps
- OPU (TVLSI): não obtive o texto. A tese da UCLA em escholarship.org devolveu HTML em vez de PDF. Formato das instruções, linguagem do RTL e FPGAs (de memória: Xilinx XC7K325T e XC7Z100) ficam sem fonte lida.
- FPGA AI Suite: as páginas do "Architecture Optimizer" não abriram. É a peça comercial mais próxima de "dimensionar para um conjunto de redes" e precisa ser lida no Handbook (seção de opções do otimizador de arquitetura).
- hls4ml para TinyML (arXiv 2206.11791) foi baixado mas não lido; não é overlay e sim fluxo de dados.
- Motores compactos da Lattice (sensAI, CNN Compact Accelerator IP) e da Efinix (TinyML Platform, sobre o RISC-V Sapphire): não pesquisados com fonte primária. De [MEMÓRIA], o da Efinix tem repositório público e o da Lattice é IP fechado.
- Não pesquisei Vis-TOP, o overlay de paralelismo fino da TRETS 2022 (doi 10.1145/3519598) nem RSN (arXiv 2411.17966), que apareceram nas buscas.

## 9. Existe overlay cujo conjunto de instruções e datapath são podados automaticamente para uma família de redes (análogo a ASIP)?

### Takeaway
Não achei trabalho que faça exatamente isso num motor único: receber um conjunto de redes e emitir um overlay cujo repertório de instruções e datapath contêm só o que a união delas usa. Há quatro aproximações parciais, cada uma com nome próprio: "synthesis specialization" (Brainwave), overlay "customizable" com kernels removíveis (Intel DLA), `optimizeConfigurationForNetwork` (MathWorks, uma rede) e "ASIP network generation" (Plagwitz et al., vários núcleos ASIP, um conjunto de instruções por núcleo).

### Cited Findings
- Brainwave: parâmetros de datapath e precisão escolhidos por modelo na síntese; avaliação por instâncias em três FPGAs e latência contra GPU e contra uma máquina de fluxo de dados ideal. [LIDO] ([ISCA 2018](https://www.microsoft.com/en-us/research/uploads/prod/2018/06/ISCA18-Brainwave-CameraReady.pdf))
- Intel DLA: kernels auxiliares removidos quando a rede não os usa; Xbar gerado da descrição prototxt; avaliação por quadros/s e por custo de área da rede VLIW (cerca de 1%). [LIDO] ([arXiv 1807.06434](https://arxiv.org/pdf/1807.06434))
- MathWorks: função que lê uma rede e desliga blocos (segmentação), liga outros (softmax), ajusta memórias e número de threads para uma meta de quadros/s; avaliação por `estimatePerformance` e `estimateResources`. [PÁGINA] ([optimizeConfigurationForNetwork](https://www.mathworks.com/help/deep-learning-hdl/ref/dlhdl.processorconfig.optimizeconfigurationfornetwork.html))
- VTA: exploração de hardware por carga com poda por modelo de recursos e SuccessiveHalving; "ALU operations" listadas como botão de arquitetura. [LIDO] ([arXiv 1807.04188](https://arxiv.org/pdf/1807.04188))
- Plagwitz, Hannig, Teich, Keszöcze, "Compiler-based Processor Network Generation for Neural Networks on FPGAs", MBMV 2024, p. 41 a 52: a partir de uma rede em PyTorch gera uma rede de núcleos ASIP; "each instantiated core is assigned a portion of neurons to execute a given NN" em paralelo e em pipeline, "tailoring the instruction set of each core to the computations of the neurons"; extensões de instrução específicas de ML com ALU de largura restrita e funções de ativação geradas de C/C++; exploração de espaço de projeto sobre recursos, latência e vazão. [PÁGINA, só o resumo] ([FAU CRIS](https://cris.fau.de/publications/316851229/))
- NVDLA: poda manual por macros `*_DISABLE` no `.spec`. [LIDO] ([nv_small.spec](https://github.com/nvdla/hw/blob/master/spec/defs/nv_small.spec))
- O artigo do hls4ml de 2025 classifica aceleradores em "(1) software-controllable, overlay-based or (2) custom hardware generators" e define overlay como "a fixed microarchitecture in FPGA fabric, which is controllable from software". [LIDO, seção 12] ([arXiv 2512.01463](https://arxiv.org/pdf/2512.01463))

### Inferências
- A literatura trata "overlay" como microarquitetura fixa (definição do artigo do hls4ml) e trata especialização como ajuste de tamanhos e de blocos opcionais. A ideia de derivar o repertório de instruções do uso real das redes, como em ASIP, aparece nomeada só no trabalho de Plagwitz et al., e ali para uma rede e muitos núcleos pequenos, não para uma família e um motor. Deduzido do conjunto de fontes acima.
- Um gerador que una os requisitos de N redes e emita o motor mínimo comum parece ser lacuna na literatura aberta. Essa conclusão vale só até onde foram as buscas: duas consultas estendidas em inglês, sem IEEE Xplore nem ACM DL por dentro. O FPGA AI Suite pode fazer algo próximo no mundo comercial (ver lacuna na seção 8).
- A avaliação usual nesses trabalhos é: recursos pós-fit, vazão ou latência por rede, e comparação com GPU/CPU ou com acelerador específico de rede. Só Brainwave e DLA quantificam o custo da programabilidade em si.

### Gaps
- Texto integral do MBMV 2024 não lido; números e FPGA usados desconhecidos.
- Não busquei termos como "application-specific overlay", "NN-ASIP", "instruction-set extension for neural networks RISC-V automatic" em bases pagas. A busca trouxe um artigo de 2025 sobre extensões de ISA RISC-V para inferência (arXiv 2511.06955) que, pelo resumo, usa operações fixas e não poda automática; não li.
- Literatura clássica de ASIP para DSP (LISA, Codasip, nML) aplicada a redes neurais não foi coberta.

## 10. Overlays para redes muito pequenas (milhares a dezenas de milhares de parâmetros, densas e conv 1D) com latência fixa, para instrumentação ou front-end de detector

### Takeaway
Não achei overlay programável desenhado para redes desse porte com latência determinística em firmware de detector. O que existe nesse nicho é fluxo de dados (hls4ml, da4ml) e multiplexação no tempo feita à mão para uma rede fixa (trigger de z-vértice do Belle II). O único motor reutilizável voltado à comunidade científica, cgra4ml, mira redes grandes e depende de CPU e DMA.

### Cited Findings
- Belle II, trigger neural de z-vértice: MLP com 27 entradas, uma camada oculta de 81 neurônios e 2 saídas; orçamento de latência do trigger de nível 1 de 5 µs do front-end à decisão global; vazão de 31,75 MHz citada para a versão anterior; multiplexação no tempo de MACs por neurônio e uso balanceado de DSP e LUT; redução de 40% em DSPs por reescalonamento; FPGA Virtex-6. O texto observa que a multiplexação aumenta a latência e exige registradores, multiplexadores e um controlador. [LIDO, seções 1, 4 e 5] ([arXiv 1910.13679](https://arxiv.org/pdf/1910.13679))
- cgra4ml situa o problema: triggers do LHC exigem latência abaixo do microssegundo e vazão de 40 MHz; hls4ml é a ferramenta usual; cgra4ml "aims to fill the gap" para modelos "too big to implement with hls4ml and finn". Para o Jet Tagger (117 mil operações, 4 camadas densas), "hls4ml remains more resource- and power-efficient for simple, compact models". [LIDO, seções 2 e 6.5] ([arXiv 2408.15561](https://arxiv.org/pdf/2408.15561))
- hls4ml: na estratégia Resource, o fator de reuso RF define quantas multiplicações compartilham um MAC; pesos em BRAM; a latência fim a fim "is typically higher" que nas estratégias Latency e DA. [LIDO, seção sobre estratégias] ([arXiv 2512.01463](https://arxiv.org/pdf/2512.01463))
- Leitura de qubits: trabalho que paraleliza totalmente o modelo no FPGA para eliminar a multiplexação no tempo e reduzir latência. [TRECHO] ([arXiv 2407.03852](https://arxiv.org/abs/2407.03852))
- da4ml: aritmética distribuída para redes de latência ultrabaixa, alternativa aos gabaritos do hls4ml. [TRECHO, PDF baixado e não lido] ([arXiv 2507.04535](https://arxiv.org/pdf/2507.04535))
- Brainwave em modelo pequeno (GRU h=512, um passo): 0,013 ms contra 0,00017 ms da máquina de fluxo de dados ideal, com 0,5% de utilização. [LIDO, Tabela V] ([ISCA 2018](https://www.microsoft.com/en-us/research/uploads/prod/2018/06/ISCA18-Brainwave-CameraReady.pdf))

### Inferências
- O fator de reuso do hls4ml é multiplexação no tempo dentro de um circuito específico de rede: pesos e topologia ficam fixos no bitstream. Não é overlay, porque trocar a rede exige nova síntese. Deduzido da descrição da estratégia Resource.
- Os overlays levantados nas seções 1 a 8 dependem de CPU hospedeira, DMA e memória externa (VTA, Gemmini, Tensil, MathWorks, cgra4ml, NVDLA), o que torna a latência dependente de barramento e de software. Nenhum declara latência fixa em ciclos como propriedade. Deduzido das arquiteturas; nenhuma fonte lida discute determinismo.
- Um motor programável mínimo, sem CPU, com programa e pesos em memória interna e contagem de ciclos fixa por rede, para MLP e conv 1D de poucos milhares de parâmetros, parece não ter sido publicado como ferramenta. Vale a ressalva de cobertura da seção 9: uma busca estendida, sem anais de TWEPP, IEEE NSS/RT ou JINST por dentro.

### Gaps
- Não pesquisei anais de instrumentação (TWEPP, IEEE Real Time, JINST) nem notas internas de experimentos; trabalhos desse tipo costumam estar lá e não em arXiv cs.AR.
- Números de recursos e latência final do trigger do Belle II (Fig. 7 do artigo) não extraídos.
- Não verifiquei se o trigger do Belle II permite trocar pesos sem ressintetizar (parece que sim, por registradores, mas não li).

## 11. Sobrecusto de área e latência de overlays frente a circuito de fluxo de dados para a mesma rede

### Takeaway
Poucos artigos medem os dois lados. Os três que achei apontam na mesma direção: o custo da programabilidade é pequeno em redes grandes (cerca de 1% de área no DLA, 1,26x de latência no Brainwave) e grande em redes pequenas (1,5x a 3,7x em LUTs no Jet Tagger do cgra4ml contra hls4ml; dezenas de vezes em latência no Brainwave com modelo pequeno).

### Cited Findings
- cgra4ml contra hls4ml, Jet Tagger, 250 MHz (Tabela 5): cgra4ml com 8x12 PEs usa 32451 FFs e 17959 LUTs, 4,5 BRAMs, 3,772 W; com 16x32 PEs, 64066 FFs e 43320 LUTs, 4,147 W. hls4ml com RF 1, 16 e 64 usa 21428, 20991 e 21335 FFs; 11810, 11986 e 11963 LUTs; 5, 5 e 7 BRAMs; 3,642, 3,579 e 3,513 W. [LIDO, Tabela 5] ([arXiv 2408.15561](https://arxiv.org/pdf/2408.15561))
- cgra4ml, microbenchmark de camadas densas 16x16 em ZCU104, lote 32, CGRA 16x32: recursos do cgra4ml constantes com a profundidade, os do hls4ml crescem linearmente; latência cresce linearmente nos dois, com inclinação menor no hls4ml. Três regimes: 4 a 8 camadas, cgra4ml tem menor latência com mais recursos; 12 a 24 camadas, hls4ml ganha em latência e em recursos; acima de 28, cgra4ml compensa pelo recurso constante se a aplicação tolerar a latência maior. [LIDO, seção 6.3 e Fig. 13] ([arXiv 2408.15561](https://arxiv.org/pdf/2408.15561))
- cgra4ml, iso-recurso em Pynq-Z2 a 150 MHz: a maior camada densa que o hls4ml encaixa com RF 1 tem 2048 MACs; para crescer linearmente a carga o RF precisa crescer quase exponencialmente; com RF 512 a latência do hls4ml passa a do cgra4ml. Recomendação dos autores: hls4ml quando o modelo cabe com RF baixo. [LIDO, seção 6.3 e Fig. 14] ([arXiv 2408.15561](https://arxiv.org/pdf/2408.15561))
- cgra4ml: PointNet (três conv 1D, três densas) não sintetiza com hls4ml na ZCU104 e roda no CGRA. [LIDO, seção 6.5] ([arXiv 2408.15561](https://arxiv.org/pdf/2408.15561))
- Intel DLA: controle e reprogramação custam cerca de 3000 LUTs, perto de 1% do Arria 10 1150; os autores afirmam "without incurring any performance or efficiency overhead" e que "typical overlays have large overhead". É alegação dos autores sobre o próprio projeto, sem circuito de fluxo de dados da mesma rede medido ao lado. [LIDO, seções I e II-A] ([arXiv 1807.06434](https://arxiv.org/pdf/1807.06434))
- Brainwave contra máquina de fluxo de dados ideal (SDM), Tabela V, valores na seção 7 destas notas. [LIDO] ([ISCA 2018](https://www.microsoft.com/en-us/research/uploads/prod/2018/06/ISCA18-Brainwave-CameraReady.pdf))
- NPE compara-se a aceleradores específicos de BERT (FTRANS) e argumenta que blocos dedicados por não linearidade ficam ociosos a maior parte do tempo; as NVUs custam de 3,7% a 15% das LUTs do Z-7100. [LIDO, seções 2 e 8] ([arXiv 2104.06535](https://arxiv.org/pdf/2104.06535))
- Um artigo de comparação afirma que FINN-R, por ser fluxo de dados com memória no chip, tem latência menor que implementações em overlay. [TRECHO] ([arXiv 2504.16173, survey para aplicações espaciais](https://arxiv.org/pdf/2504.16173))

### Inferências
- No Jet Tagger a razão de LUTs cgra4ml/hls4ml(RF 1) é 1,52x com 8x12 PEs e 3,67x com 16x32; em FFs, 1,51x e 2,99x. Calculado da Tabela 5. A tabela que li não traz a latência do Jet Tagger, então a razão de latência para essa rede fica em aberto.
- O custo relativo do overlay depende do tamanho da rede frente ao tamanho mínimo do motor: abaixo de certo porte, o circuito dedicado é menor que a infraestrutura fixa do overlay (controle, buffers, interfaces AXI). Deduzido dos regimes do cgra4ml e da Tabela V do Brainwave. Um overlay que se pretenda competitivo em redes pequenas precisa de piso de área muito abaixo dos 18 mil LUTs do cgra4ml 8x12.
- Os números do cgra4ml incluem interfaces AXI e medem lote de 16 ou 32, com pesos vindos de DDR; não representam um motor autônomo com pesos em BRAM. Deduzido da descrição do experimento.

### Gaps
- Não achei comparação lado a lado, mesma rede e mesma placa, entre VTA/Tensil/NVDLA e FINN ou hls4ml.
- O survey de Boutros, Arora e Betz (2024, "FPGA Architecture for Deep Learning: Survey & Future Directions"), citado pelo hls4ml como referência sobre overlays, não foi lido.
- Latência do Jet Tagger no cgra4ml e Fig. 13/14 em números absolutos não extraídas (são gráficos).

## 12. Tabela comparativa

### Takeaway
Dos nove itens com fonte lida, só Gemmini, cgra4ml, CFU Playground e MathWorks recebem manutenção em 2026; dimensionamento automático a partir de redes existe em MathWorks (uma rede), VTA (exploração por carga, abandonada), Intel DLA/FPGA AI Suite (fechado) e Brainwave (fechado).

### Cited Findings
Fontes e procedência de cada célula estão nas seções indicadas na última coluna. "n/c" significa não conferido nesta pesquisa.

| Ferramenta | Forma | Linguagem do hardware | HLS ou dependência de fornecedor | Configurável antes da síntese | Dimensionamento automático a partir de redes | FPGAs | Manutenção | Fonte |
|---|---|---|---|---|---|---|---|---|
| VTA | Overlay com ISA de tarefa + microcódigo, JIT no host | Chisel; HLS C++ (Xilinx); OpenCL (Intel) | Chisel gera Verilog; HLS exige Vivado HLS; OpenCL exige SDK Intel | 9 campos numéricos no JSON: larguras, forma do GEMM, lote, 4 buffers | Sim no artigo: exploração por carga com poda e SuccessiveHalving, uma rede. Não é comando pronto no repositório (n/c) | Pynq-Z1, Ultra96, ZCU104, DE10-Nano, placas OpenCL Intel | Abandonado. Último commit 2022-01-27; fora do TVM desde a v0.19.0 | [tvm-vta](https://github.com/apache/tvm-vta), seção 1 |
| NVDLA | Coprocessador configurado por registradores | Verilog | Sem IP de fornecedor; RAMs comportamentais de ASIC | Arquivo `.spec`: liga/desliga blocos, Atomic-C/K, CBUF, vazões, barramentos | Não. Escolha manual; há planilha estimadora | Portes de terceiros (n/c) | Abandonado. `master` 2019-08-13, `nvdlav1` 2018-04-19 | [nvdla/hw](https://github.com/nvdla/hw), seção 2 |
| Gemmini | Gerador de acelerador RoCC para SoC RISC-V | Chisel | Sem fornecedor; exige Chipyard e núcleo Rocket/BOOM | Dimensões da malha, fluxo de dados, tipos, scratchpad, acumulador, filas, DMA | Não. Exploração manual | FireSim como simulador; alvo é ASIC (FPGA final n/c) | Ativo. Commit 2026-11-10 | [ucb-bar/gemmini](https://github.com/ucb-bar/gemmini), seção 3 |
| Angel-Eye | Overlay CNN com instruções LOAD/SAVE/CALC | n/c (Verilog, de memória) | Xilinx Zynq | Parametrizado (níveis de paralelismo da matriz de PEs) | Não descrito | XC7Z045, XC7Z020 | Artigo de 2018, sem código aberto | [TCAD 2018](https://people.eecs.berkeley.edu/~alanmi/publications/other/tcad18_angeleye.pdf), seção 4 |
| Xilinx DPU | Processador microcodificado, ISA por arquitetura | Fechado | Só AMD/Xilinx, Vitis AI | Parâmetros de recursos do IP (detalhes no PG338, n/c) | Não (n/c) | Zynq UltraScale+, Kria, Versal, Alveo V70 | Comercial; estado em 2026 n/c | [Vitis AI 3.5](https://xilinx.github.io/Vitis-AI/3.5/html/docs/workflow-system-integration), seção 4 |
| Tensil | Gerador de overlay (TCU), 6 opcodes fixos | Chisel 3.5.3 | Memórias inferidas ou macros Xilinx; fluxo e driver Xilinx/PYNQ | `.tarch` JSON, 11 campos: tipo de dado, largura do vetor, profundidades, threads | Não documentado | Arty A7-100T, Cmod A7, PYNQ-Z1, Ultra96-V2, ZCU104 | Morto. Commit 2022-08-17; arquivado em 2025-10-26; site fora do ar | [tensil-ai/tensil](https://github.com/tensil-ai/tensil), seção 5 |
| MathWorks DL HDL Toolbox | IP de processador com kernels conv, fc, custom e escalonador | HDL gerado por HDL Coder | Proprietário (MATLAB + HDL Coder); alvo genérico e `UseVendorLibrary` off existem; ferramentas listadas: Vivado, ISE, Quartus | Módulos e blocos liga/desliga, threads, memórias, tipo de dado, frequência, camadas custom | Sim: `optimizeConfigurationForNetwork`, uma rede, com meta opcional de quadros/s | ZCU102, ZC706, Arria 10 SoC, placas custom; famílias até Stratix 10 e Cyclone 10 GX; Cyclone V ausente | Ativo. Documentação R2026b, Vivado 2025.1 | [ProcessorConfig](https://www.mathworks.com/help/deep-learning-hdl/ref/dlhdl.processorconfig-class.html), seção 6 |
| Brainwave | Soft NPU vetorial, 15 instruções encadeadas | n/c | Intel (Quartus); fechado | Dimensão nativa, pistas, tiles MVM, MRF, MFUs, precisão BFP | Sim, "synthesis specialization" por modelo; procedimento não publicado como ferramenta | Stratix V D5, Arria 10 1150, Stratix 10 280 | Interno da Microsoft; artigo de 2018 | [ISCA 2018](https://www.microsoft.com/en-us/research/uploads/prod/2018/06/ISCA18-Brainwave-CameraReady.pdf), seção 7 |
| Intel DLA / FPGA AI Suite | Overlay com rede VLIW e kernels auxiliares em Xbar | OpenCL (artigo); IP fechado (produto) | Só Intel/Altera | Vetorização Q/P/C/K_VEC, buffers, kernels presentes; `.arch` no produto | Sim no artigo: Xbar gerado do prototxt, kernel sem uso removido. Produto: otimizador de arquitetura para modelo ou conjunto (só trecho) | Arria 10 (artigo); famílias Altera atuais (n/c) | Produto comercial ativo (docs 2025-3) | [arXiv 1807.06434](https://arxiv.org/pdf/1807.06434), seção 8 |
| OPU / Light-OPU | Overlay CNN com ISA e compilador | n/c | Xilinx (n/c) | n/c | Trabalho dual-core gera hardware a partir de alocação de PEs para conjunto de CNNs (lido em parte) | n/c | Acadêmico, 2019 a 2021; código n/c | [arXiv 2110.01103](https://arxiv.org/pdf/2110.01103), seção 8 |
| NPE | Overlay para NLP (BERT) com unidade vetorial microprogramada | n/c | Xilinx Zynq Z-7100 | Largura da NVU (256 a 2048), MMU de 8 ou 16 bits | Não | Zynq Z-7100 | Artigo de 2021, sem código aberto conhecido | [arXiv 2104.06535](https://arxiv.org/pdf/2104.06535), seção 8 |
| DNNWeaver v2 | Framework de acelerador DNN | n/c (Verilog, de memória) | Vivado 2018.2 | n/c | n/c | n/c | Abandonado. Commit 2019-04-22 | [dnnweaver2](https://github.com/hsharma35/dnnweaver2), seção 8 |
| cgra4ml | CGRA de motor único reutilizado por camada, com runtime C | SystemVerilog | Sem fornecedor; AXI e DMA abertos; ASIC e FPGA | Linhas e colunas de PEs, larguras de bits, cache de pesos, profundidade de RAMs | Não. Regras práticas para o usuário | ZCU104, Pynq-Z2; ASIC | Ativo (artigo TRETS de março de 2026; repositório n/c) | [arXiv 2408.15561](https://arxiv.org/pdf/2408.15561), seção 8 |
| CFU Playground | RISC-V (VexRiscv) + unidade de função custom, TFLM | Verilog/Amaranth (CFU), SpinalHDL (CPU), LiteX | Toolchain aberta ou de fornecedor | CPU e CFU livres; especialização manual por modelo | Não. Perfilamento e projeto manuais | Arty A7, ULX3S, Fomu (iCE40UP5k), ECP5, CrossLink | Manutenção leve. Commit 2026-02-26 | [arXiv 2201.01863](https://arxiv.org/pdf/2201.01863), seção 8 |
| ASIP network (Plagwitz et al.) | Rede de núcleos ASIP, um conjunto de instruções por núcleo | n/c | n/c | Número de núcleos, partição de neurônios, extensões de instrução | Sim: gerado de uma rede PyTorch, instruções ajustadas aos neurônios de cada núcleo | n/c | Artigo de workshop, 2024; código n/c | [FAU CRIS](https://cris.fau.de/publications/316851229/), seção 9 |

### Inferências
- Nenhuma linha combina as cinco propriedades: aberto, HDL sem dependência de fornecedor, repertório de operações podado pelo uso, dimensionamento automático sobre um conjunto de redes, e piso de área adequado a redes de poucos milhares de parâmetros. Deduzido da tabela; vale dentro da cobertura declarada nas lacunas das seções 9 e 10.

### Gaps
- Células "n/c" precisam de leitura das fontes primárias indicadas antes de entrar em texto final.
- Não cobri: Efinix TinyML, Lattice sensAI, Microchip VectorBlox (overlay sobre MXP), Vitis AI em 2026, Snowflake/nn-X, DnnWeaver original, f-CNNx, e overlays para transformers posteriores a 2022.
