# Produtos comerciais de inferência de redes neurais dos fabricantes de FPGA (estado em 2026-12-03)

Legenda de procedência usada em cada item:

- **[P-lido]** fonte primária do fabricante que abri e li nesta sessão.
- **[P-trecho]** fonte primária do fabricante que NÃO consegui abrir; o conteúdo vem do trecho devolvido pelo buscador. Tratar como não conferido.
- **[S]** fonte secundária (imprensa, blog de terceiros).
- **[Inf]** inferência minha, com a base indicada.

Limitação geral de acesso nesta sessão: `altera.com`, `community.altera.com`, `businesswire.com`, `globenewswire.com`, `hpcwire.com`, `allaboutcircuits.com`, `engineering.com` e `microchip.com/.../corevectorblox` devolveram HTTP 403 a cliente automatizado. As páginas de documentação da FPGA AI Suite em `intel.com/content/www/us/en/docs/programmable/...` agora redirecionam para um redirecionador de 404 (a documentação migrou para `docs.altera.com`, cujos links curtos devolveram 404). `web.archive.org` não é alcançável pela ferramenta. `vitisai.docs.amd.com/en/gen-1/...` exige login. Consequência: **quase tudo sobre a Altera abaixo é [P-trecho] ou [S]**, e as perguntas finas sobre o Architecture Optimizer ficaram sem leitura direta do manual.

## 1. Altera FPGA AI Suite: arquitetura, Architecture Optimizer, famílias, modos, versão, licença

### Takeaway
A FPGA AI Suite clássica é um IP overlay parametrizado por um arquivo `.arch`, programado por um grafo compilado pelo `dla_compiler` a partir de OpenVINO IR; o Architecture Optimizer recebe restrições de recurso e gera um `.arch` ajustado para maximizar fps. A versão 2026.1.1 (30/04/2026, Quartus Prime Pro 26.1) acrescentou, em beta, um "spatial compiler" que mapeia a rede no tecido da FPGA como dataflow em streaming, com suporte inicial a MLP: a Altera passou a oferecer as duas formas (overlay e dataflow). Não consegui ler o manual de 2026.1.1, então o que o spatial compiler emite (RTL por rede ou IP cifrado) continua sem confirmação.

### Cited Findings

Versão e data
- A versão mais recente que encontrei é a FPGA AI Suite 2026.1.1, anunciada em 30/04/2026, com suporte ao Quartus Prime Pro Edition 26.1. A imprensa grafa "26.1.1"; a página de produto e a de download grafam "2026.1.1". [P-trecho] [Altera Newsroom](https://www.altera.com/newsroom/news/press-release/altera-fpga-ai-suite-26-1-1-deterministic-physical-ai-spatial-architecture); [Business Wire](https://www.businesswire.com/news/home/20260430098695/en/Altera-Brings-Determinism-to-Physical-AI-Systems-with-Latest-Release-of-FPGA-AI-Suite); [página de download](https://www.altera.com/downloads/add-development-tools/fpga-ai-suite-version-2026-1-1)
- O exemplo de projeto SoC publicado pela Altera em GitHub Pages para a release 26.1 declara FPGA AI Suite 2026.1.1 e Quartus Prime Pro 26.1. [P-lido] [altera-fpga.github.io rel-26.1, SoC Design Example](https://altera-fpga.github.io/rel-26.1/ed-ai-suite/agilex5/soc/fpga_ai_suite_soc_design_example/)
- O README do repositório de exemplos diz que as releases são marcadas `rel-<versão>` e dá como exemplo `rel-26.3-1`. Não há lista de tags na captura. [P-lido] [github.com/altera-fpga/agilex-ed-ai-suite](https://github.com/altera-fpga/agilex-ed-ai-suite)

Arquitetura overlay e fluxo
- O `dla_compiler` compila a rede para um arquivo de arquitetura (`.arch`) e um tamanho de batch específicos; a saída é `CompiledNetwork.bin` (no fluxo Ahead-Of-Time). O mesmo `.arch` tem de ser dado ao compilador e ao `dla_build_example_design.py`. A pilha de execução é OpenVINO, o plugin de runtime da FPGA AI Suite e o driver da placa. [P-lido] [SoC Design Example rel-26.1](https://altera-fpga.github.io/rel-26.1/ed-ai-suite/agilex5/soc/fpga_ai_suite_soc_design_example/)
- Forma básica da chamada: `dla_compiler --network-file <lista de XML OpenVINO IR> --march <arquivo .arch>`. [P-trecho] [FPGA AI Suite Handbook 2025.3, "Compiling a Graph"](https://www.intel.com/content/www/us/en/docs/programmable/863373/2025-3/compiling-a-graph.html)
- `k_vector` (KVEC) define quantos filtros o PE Array processa de uma vez; valores legais 4 a 128, múltiplo de `c_vector`; "Typically the architecture optimizer is used to set this parameter". `c_vector` (CVEC) define o tamanho do produto interno em cada PE; faixa 4, 8, 16, 32, 64 no Handbook 2025.3. Com o módulo depthwise, `k_vector` tem de ser igual a `c_vector`. O exemplo `AGX7_Generic.arch` usa `k_vector : 32` e `c_vector : 16`. [P-trecho] [Handbook 2025.3, Global Parameters](https://www.intel.com/content/www/us/en/docs/programmable/863373/2025-3/parameter-group-global-parameters.html); [Handbook 2025.3, Architecture File Breakdown](https://www.intel.com/content/www/us/en/docs/programmable/863373/2025-3/architecture-file-breakdown.html)
- Conflito entre versões: o IP Reference Manual 2024.3 diz que todos os valores de `c_vector` e `k_vector` da arquitetura têm de ser iguais; o Handbook 2025.3 permite valores diferentes com a regra do múltiplo. [P-trecho] [IP Reference Manual 2024.3](https://www.intel.com/content/www/us/en/docs/programmable/768974/2024-3/parameter-group-global-parameters.html); contradito por [Handbook 2025.3](https://www.intel.com/content/www/us/en/docs/programmable/863373/2025-3/parameter-group-global-parameters.html)

Architecture Optimizer
- O otimizador consome especificações de recurso da FPGA (ALMs, DSPs, blocos de RAM, metas de FPS) e gera um `.arch` otimizado. [P-trecho] [Handbook 2025.3, "The Tool Flow"](https://www.intel.com/content/www/us/en/docs/programmable/863373/2025-3/the-tool-flow.html)
- O otimizador parte de uma arquitetura base e modifica parâmetros para atingir a maior vazão em fps. [P-trecho] [Compiler Reference Manual 2024.3, "Generating an Architecture for Highest..."](https://www.intel.com/content/www/us/en/docs/programmable/768972/2024-3/generating-an-architecture-for-highest.html)
- Em 2026.1.1 o otimizador ganhou suporte a dois modos que antes pediam configuração manual: multi-lane (mais desempenho) e DDR-free (toda a memória dentro da FPGA, menor latência). [P-trecho] [Altera Community, tag "fpga ai suite"](https://community.altera.com/tag/fpga%20ai%20suite); a página de produto lista "Architecture Optimizer Enhancements" sem detalhe [P-trecho] [página de produto](https://www.altera.com/products/development-tools/fpga-ai-suite)

Spatial compiler (2026.1.1, beta)
- A página de produto descreve "Public release (beta) of the new spatial compiler, a new architectural option with MLP support". [P-trecho] [página de produto](https://www.altera.com/products/development-tools/fpga-ai-suite)
- Cobertura de imprensa: o spatial compiler mapeia a rede diretamente no hardware da FPGA em dataflow de streaming, em vez do processamento sequencial; objetivo declarado é determinismo e latência previsível. [S] [Engineering.com](https://www.engineering.com/altera-updates-fpga-ai-suite-for-edge-ai-deployment/); [ENGtechnica](https://engtechnica.com/altera-adds-spatial-compiler-to-fpga-ai-suite-for-edge-ai/)
- Números de marketing "28x" menos latência e "80%" menos recursos apareceram num trecho de busca atribuído à Altera; uma segunda busca não os reencontrou. Sem condição de teste conhecida. [P-trecho, fraco] [Altera Community](https://community.altera.com/tag/fpga%20ai%20suite)
- O repositório de exemplos tem `spatial_examples/` com "how to use the spatial compiler, emulation, and developer API for different models". Modelos "handcrafted": `lstm_addition`, `magika`, `mnist_mlp`, `sequential`, `tiny_story`. Exemplos de compilador: `autoencoder`, `gptneo`, `magika`, `qwen`, `resnet8`. No Agilex 7 OFS ED rodam todos; no Agilex 5 JTAG ED só `resnet8` e `magika` (via `magika_spatial_small.py`). [P-lido] [spatial_examples/README.md](https://raw.githubusercontent.com/altera-fpga/agilex-ed-ai-suite/main/spatial_examples/README.md); [README do repositório](https://github.com/altera-fpga/agilex-ed-ai-suite)
- O único projeto de plataforma "spatial" listado é `agx5e_modular_spatial_jtag` (Agilex 5E Modular Development Kit, hostless por JTAG). [P-lido] [github.com/altera-fpga/agilex-ed-ai-suite](https://github.com/altera-fpga/agilex-ed-ai-suite)

Famílias suportadas
- Exemplos de projeto de 2026.1.1 cobrem Agilex 3 (Agilex 3C Development Kit, hostless JTAG e SoC M2M), Agilex 5 (E-Series 065B Modular: JTAG, PCIe, SoC), Agilex 7 (DE10-Agilex, I-Series, N6001: PCIe e SoC) e Arria 10 SX SoC (`a10_soc_m2m`/`s2m`). [P-lido] [github.com/altera-fpga/agilex-ed-ai-suite](https://github.com/altera-fpga/agilex-ed-ai-suite); [SoC Design Example rel-26.1](https://altera-fpga.github.io/rel-26.1/ed-ai-suite/agilex5/soc/fpga_ai_suite_soc_design_example/)
- Getting Started Guide 2024.1 lista cinco famílias: Agilex 5, Agilex 7, Arria 10, Cyclone 10 GX, Stratix 10, com Quartus Prime Pro 19.2 a 23.4. O guia de 2023.1 lista Agilex 7, Arria 10, Cyclone 10 GX, Stratix 10. [P-trecho] [Getting Started Guide 2024.1, Supported FPGA Families](https://www.intel.com/content/www/us/en/docs/programmable/768970/2024-1/supported-fpga-families.html); [2023.1](https://intel.com/content/www/us/en/docs/programmable/768970/2023-1/supported-fpga-families.html)
- Nenhum resultado menciona Cyclone V, nem como suportado nem como explicitamente não suportado. [P-trecho] [mesma página](https://www.intel.com/content/www/us/en/docs/programmable/768970/2024-1/supported-fpga-families.html)

Modos hostless, streaming, DDR-free
- Modos de entrada no exemplo SoC: M2M (o runtime no host copia a imagem para a DDR da FPGA), S2M (entrada em streaming vai para memória no dispositivo e o runtime, HPS ou máquina de estados em RTL, move para o IP) e Direct ("Data is streamed directly in and out of the FPGA on-chip memory"). Os `.arch` com sufixo `LayoutTransform` habilitam a transformação de layout interna, exigida para S2M em Agilex 5 e 7. [P-lido] [SoC Design Example rel-26.1](https://altera-fpga.github.io/rel-26.1/ed-ai-suite/agilex5/soc/fpga_ai_suite_soc_design_example/)
- Existem exemplos hostless por JTAG para Agilex 3 e Agilex 5. [P-lido] [github.com/altera-fpga/agilex-ed-ai-suite](https://github.com/altera-fpga/agilex-ed-ai-suite)
- DDR-free existe como modo e é pesquisável pelo otimizador em 2026.1.1. [P-trecho] [Altera Community](https://community.altera.com/tag/fpga%20ai%20suite)

Licença
- Sem licença, o bitstream para depois de 100.000 inferências ("the unlicensed IP refuses to perform any additional inference"); reprogramar a FPGA zera a contagem. O utilitário pede IP licenciado por padrão e cai para "unlicensed RTL" se não achar licença. Opções `--licensed`/`--unlicensed` na geração do IP. [P-lido] [SoC Design Example rel-26.1](https://altera-fpga.github.io/rel-26.1/ed-ai-suite/agilex5/soc/fpga_ai_suite_soc_design_example/); [README](https://github.com/altera-fpga/agilex-ed-ai-suite)
- O press release repete "license-free operation for up to 100,000 consecutive inferences". [P-trecho] [Altera Newsroom](https://www.altera.com/newsroom/news/press-release/altera-fpga-ai-suite-26-1-1-deterministic-physical-ai-spatial-architecture)

### Inferences
- A Altera é hoje "ambos" (overlay + dataflow): overlay em produção, dataflow (spatial) em beta. Base: página de produto [P-trecho] e existência de `spatial_examples/` e `agx5e_modular_spatial_jtag` [P-lido].
- O spatial compiler não está restrito a MLP na prática dos exemplos: há `resnet8`, `autoencoder`, `gptneo`, `qwen`, `lstm_addition` no repositório. A frase "MLP support" da página de produto pode descrever o estado no lançamento. Dedução a partir dos nomes dos diretórios, não de uma lista de camadas suportadas.
- O otimizador ajusta ao menos `k_vector` (o manual diz que "tipicamente" é ele quem define). Que ele também ajuste `c_vector`, profundidade do stream buffer ou habilite/desabilite módulos, não confirmei.
- Como o `dla_compiler` aceita uma lista de arquivos de rede em `--network-file`, deduzo que o otimizador pode otimizar para várias redes ao mesmo tempo. Não li a página que afirma isso.
- A menção a `rel-26.3-1` como exemplo de tag sugere que pode existir uma release 26.3 posterior à 2026.1.1. Não confirmado; pode ser só exemplo de formato.
- Cyclone V: ausente de todas as listas de famílias que vi (2023.1, 2024.1, exemplos de 2026.1.1). A suite exige Quartus Prime Pro, que não suporta Cyclone V (conhecimento prévio meu, não conferido nesta sessão). Portanto Cyclone V está fora, mas não achei frase do fabricante dizendo "não suportado".

### Gaps
- Não li nenhum manual da FPGA AI Suite diretamente (403/404). Ficam sem resposta de fonte primária: lista exata de parâmetros que o Architecture Optimizer varia; se aceita várias redes; se o IP gerado omite tipos de camada que as redes não usam (o `.arch` tem blocos de habilitação por módulo, segundo meu conhecimento prévio das versões 2023/2024, mas não reconfirmei); nomes das opções do `dla_compiler` para o otimizador.
- Não sei o que o spatial compiler emite (RTL legível, IP cifrado, projeto Quartus), nem latência em ciclos, nem a lista de famílias em que ele funciona. Onde conferir: FPGA AI Suite Handbook 2026.1.1 em docs.altera.com e os READMEs por exemplo em `spatial_examples/`.
- Lista oficial de famílias em 2026.1.1 (Stratix 10 e Cyclone 10 GX ainda constam? Agilex 9?) não conferida. Não há exemplo de projeto para elas no repositório de 2026.1.1.
- Pegada mínima do IP (ALMs/DSPs/RAM) não encontrada.

## 2. AMD DPU / Vitis AI / NPU IP

### Takeaway
O DPU é um processador microcodificado overlay com conjunto de instruções próprio, configurado à mão no Vivado (B512 a B4096 e opções), que executa o `.xmodel` gerado pelo compilador do Vitis AI; exige um SoC com processador (Zynq UltraScale+, Kria, Versal) e não há dimensionamento automático a partir da rede. A partir do Vitis AI 5.1 a AMD substituiu o DPU pelo NPU IP (AI Engines + PL) para Versal AI Edge e AI Edge Gen 2; os DPU de Zynq UltraScale+ estão em modo de manutenção, e o suporte a Zynq-7000 foi descontinuado.

### Cited Findings

Arquitetura e instruções
- O DPU é "a micro-coded processor with its Instruction Set Architecture"; o compilador do Vitis AI produz um `.xmodel` executável por rede; o DPU executa as instruções desse arquivo, e cada arquitetura de DPU tem seu próprio conjunto de instruções. [P-lido] [Vitis AI 3.5, DPU IP Details and System Integration (atualizado em 19/07/2023)](https://xilinx.github.io/Vitis-AI/3.5/html/docs/workflow-system-integration.html)
- DPUCZDX8G: uma interface AXI escrava para registradores de configuração e status, uma AXI mestre para busca de instruções. [P-lido] [PG338 v4.1 (23/01/2023), Features](https://docs.amd.com/r/en-US/pg338-dpu/Features)

Configurabilidade do DPUCZDX8G
- Variantes B512, B800, B1024, B1152, B1600, B2304, B3136, B4096; até quatro instâncias homogêneas por SoC. [P-lido] [PG338 v4.1, Features](https://docs.amd.com/r/en-US/pg338-dpu/Features)
- Três dimensões de paralelismo: pixel (PP), canal de entrada (ICP) e canal de saída (OCP), com ICP = OCP; pico de operações por ciclo = PP*ICP*OCP*2. B512: PP 4, ICP 8. B1024: PP 8, ICP 8. B4096: PP 8, ICP 16. [P-lido] [PG338 v4.1, Architecture of the DPUCZDX8G](https://docs.amd.com/r/en-US/pg338-dpu/Architecture-of-the-DPUCZDX8G)
- Opções com seção própria no guia: Architecture, RAM Usage, Channel Augmentation, DepthwiseConv, ElementWise Multiply, AveragePool, ReLU Type, Softmax, Number of DPU Cores. [P-lido, só títulos do sumário] [PG338 v3.4, Configuration Options](https://docs.amd.com/r/3.4-English/pg338-dpu/Configuration-Options)
- Aba Advanced: modo de clock da S-AXI, clock gating de `dpu_2x`, DSP Cascade (comprimento máximo da cadeia de DSP48E), DSP Usage (low: DSP só multiplica; high: multiplica e acumula), UltraRAM, Timestamp. DSP usage low em relação a high: B512 +1418 LUTs, +1903 registradores, -32 DSPs; B4096 +3900 LUTs, +7359 registradores, -128 DSPs. [P-lido] [PG338 v3.4, Advanced Tab](https://docs.amd.com/r/3.4-English/pg338-dpu/Advanced-Tab)
- Operadores suportados: convolução e convolução transposta, depthwise, max e average pooling, ReLU, ReLU6, Leaky ReLU, Hard Sigmoid, Hard Swish, elementwise soma e multiplicação, dilation, reorg, correlação 1D/2D, argmax, fully connected, softmax, concat, batch normalization. [P-lido] [PG338 v4.1, Features](https://docs.amd.com/r/en-US/pg338-dpu/Features)

Pegada de recursos
- Exemplo em ZCU102 com RAM usage low, DSP usage low e channel augmentation: B512 usa 27.893 LUTs, 35.435 registradores, 73,5 BRAM, 78 DSPs; B4096 usa 53.540 LUTs, 105.008 registradores, 257 BRAM, 562 DSPs. Channel augmentation soma cerca de 3.121 LUTs em B512. [P-trecho] [PG338 v3.4, Resource Use](https://docs.amd.com/r/3.4-English/pg338-dpu/Resource-Use)

Dispositivos
- Vitis AI 3.5: DPUCV2DX8G (Versal AI Core/AI Edge, Alveo V70; PG425), DPUCZDX8G (Zynq UltraScale+ MPSoC, Kria K26; PG338), DPUCVDX8G (Versal AI Core, VCK190; PG389), DPUCVDX8H (Versal AI Core, data center). [P-lido] [Vitis AI 3.5, System Integration](https://xilinx.github.io/Vitis-AI/3.5/html/docs/workflow-system-integration.html)
- "Support for Zynq-7000 devices has been discontinued" no histórico de revisão do PG338. O UG1414 v1.4 ainda descrevia integração em Zynq-7000 e Zynq UltraScale+. [P-trecho] [PG338 v3.4, Revision History](https://docs.amd.com/r/3.4-English/pg338-dpu/Revision-History); [UG1414 v1.4](https://docs.amd.com/r/1.4-English/ug1414-vitis-ai/Zynq-MPSoC-DPUCZDX8G)
- O README do repositório descreve os alvos como "AMD adaptable SoCs and Alveo Data Center accelerator cards". Nenhuma menção a FPGA pura sem processador. [P-lido] [github.com/Xilinx/Vitis-AI](https://github.com/Xilinx/Vitis-AI)

Estado e sucessão
- Vitis AI 3.5: projetos de referência atualizados deixam de ser fornecidos nas releases menores (x.5) para MPSoC e Versal AI Core; a AMD recomenda avaliar esses alvos com o 3.0. Linhas "not updated" na tabela de compatibilidade (DPUCZDX8G IP 4.1 em v3.5) indicam IP maduro. [P-lido] [Vitis AI 3.5, System Integration](https://xilinx.github.io/Vitis-AI/3.5/html/docs/workflow-system-integration.html); [tabela de compatibilidade, docs "6.1"](https://vitisai.docs.amd.com/en/6.1/docs/misc/version_compatibility.html)
- Vitis AI 5.0: DPUCZDX8G (Zynq UltraScale+) e DPUCVDX8G (Versal AIE) "Upgraded to enable Vivado and Vitis 2025.1 release"; VART sobre XRT 2025.1; `vitis_ai_library` não habilitada nesta release; documentação migrada para GitHub.IO. Data não consta no texto. [P-lido] [Vitis AI 5.0 release notes (fonte .rst)](https://xilinx.github.io/Vitis-AI/5.0/html/_sources/docs/reference/release_notes_5.0.rst.txt)
- Vitis AI 5.1: "first public release of Vitis AI with Neural Processing Unit (NPU) support, replacing the Deep Learning Processing Unit (DPU) architecture". Beta, alvo Versal AI Edge; produção "scheduled for Q1 2026". O NPU IP combina AI Engines e PL; "The NPU IP can be scaled in size to accommodate your requirements"; o compilador gera um "snapshot" que "contains a quantized model and instructions for execution by NPU IP"; trocar de rede não exige novo bitstream. [P-lido] [Vitis AI 5.1 Developer Guide](https://vitisai.docs.amd.com/en/5.1/index.html)
- Notas da 5.1: Vitis/Vivado 2025.1.1; precisão mista; IP NPU de 38 colunas; projeto de referência com duas instâncias de NPU. Release anterior 2025.1: dispositivos VE2202, VE2602, VE2802, VE2302; "Removes support for functional IP". 2024.2: variantes de 38, 24 e 16 colunas no VE2802 e de coluna cheia/meia coluna no VE2302. [P-lido] [Vitis AI 5.1 Release Notes](https://vitisai.docs.amd.com/en/5.1/docs/reference/release_notes.html)
- A página "latest" da documentação (sem número de versão no texto) diz: "The latest release of Vitis AI provides General Access support for two device series": Versal AI Edge Series (VEK280) e Versal AI Edge Series Gen 2 (VEK385). [P-lido] [vitisai.docs.amd.com/en/latest](https://vitisai.docs.amd.com/en/latest/index.html)
- Existe um conjunto de documentação rotulado "Vitis AI 6.1 documentation"; nele se lê que a AMD renomeou DPU para NPU a partir de 2024.1EA. [P-lido] [docs 6.1, Version Compatibility](https://vitisai.docs.amd.com/en/6.1/docs/misc/version_compatibility.html)
- O PG389 (DPUCVDX8G for Versal ACAPs) aparece no portal como versão 1.3, com data de release 2026-09-30. [P-lido, só cabeçalho] [PG389](https://docs.amd.com/r/en-US/pg389-dpucvdx8g/Introduction)

Dimensionamento automático
- A documentação 3.5 não descreve dimensionamento automático do DPU. O que existe é um método manual para dimensionar memória CMA: rodar `xdputil xmodel <modelo> -l`, ler os tamanhos e aplicar fórmulas, para um ou vários modelos. [P-lido] [Vitis AI 3.5, System Integration](https://xilinx.github.io/Vitis-AI/3.5/html/docs/workflow-system-integration.html)

Mipsology
- A AMD anunciou a compra da Mipsology (Palaiseau, França; fundada em 2015; produto Zebra) em 24/08/2023; a equipe entrou no AMD AI Group para trabalhar na pilha de software de IA da AMD (Unified AI). Valor não divulgado. [P-trecho] [blog da AMD](https://www.amd.com/en/blogs/2023/amd-acquires-mipsology-to-deepen-ai-inference-soft.html); [S] [Design & Reuse](https://www.design-reuse.com/news/54658/amd-mipsology-acquisition.html)

### Inferences
- O DPU exige processador: a busca de instruções é por AXI mestre e o escalonamento é feito pelo Vitis AI Runtime (VART) rodando em Linux no PS. A página 3.5 não afirma isso com essas palavras; é dedução da descrição da arquitetura. Não há variante documentada para FPGA pura (Artix, Kintex, Spartan) sem PS/MicroBlaze.
- Versão corrente em dezembro de 2026: no mínimo a sucessora GA da 5.1 (a página "latest" fala em General Access com Gen 1 e Gen 2), e há documentação rotulada 6.1. Não consegui ler as release notes dessa versão (login exigido), então número e data exatos da última release ficam em aberto.
- DPUCZDX8G: a última atualização que vi é na 5.0 (ferramentas 2025.1), e a 5.1 em diante trata só de NPU em Versal AI Edge. Deduzo que Zynq UltraScale+/Kria ficaram congelados na linha 5.0/DPU. Não achei anúncio formal de fim de suporte.
- Zebra: nenhuma fonte encontrada diz que o Zebra continua à venda ou que foi incorporado ao Vitis AI. Sem evidência, não afirmo nenhum dos dois.
- A data 2026-09-30 do PG389 v1.3 pode ser data de republicação no portal e não de revisão técnica; a versão 1.3 do IP corresponde ao Vitis AI 3.0 na tabela de compatibilidade.

### Gaps
- Texto das seções RAM Usage, Channel Augmentation, Softmax etc. do PG338 não foi extraído (só os títulos). Conferir em https://docs.amd.com/r/3.4-English/pg338-dpu/Configuration-Options.
- Configurações do DPUCVDX8G (C32B1 a C64B6, número de AI Engines) não lidas.
- Licença do DPU/NPU IP: não encontrei texto. Sei de memória que o DPU vinha sem custo dentro do Vivado/Vitis AI; não conferi.
- Latência por inferência: nenhuma cifra oficial lida nesta sessão.

## 3. Microchip VectorBlox Accelerator SDK e CoreVectorBlox

### Takeaway
VectorBlox é um overlay: o IP CoreVectorBlox é sintetizado uma vez num de três tamanhos (V250, V500, V1000) e a rede é trocada por software, compilando TFLite INT8 para um binário. Está ativo: SDK 3.2 com Core IP 3.2.002 para Libero 2026.1, só PolarFire e PolarFire SoC; a configuração mínima (V250 sem compressão) usa cerca de 30 mil 4LUT.

### Cited Findings
- "This is the VectorBlox 3.2 Accelerator SDK for AI/ML inference targeting Microchip's PolarFire FPGAs and SoCs." "VectorBlox 3.2 allows software-based implementation of AI deployment without reprogramming the FPGA." O SDK "compiles quantized INT8 TFLite models into binaries that can be evaluated in the SDK simulator or deployed". Formatos de saída `.vnnx`, `.hex`, `.ucomp`. [P-lido] [github.com/Microchip-Vectorblox/VectorBlox-SDK](https://github.com/Microchip-Vectorblox/VectorBlox-SDK)
- V250, V500 e V1000 são as opções de tamanho de `vnnx_compile -s`; as redes servem em "any PolarFire FPGA with a CoreVectorBlox IP instantiated". [P-lido] [VectorBlox SDK Programmer's Guide](https://raw.githubusercontent.com/Microchip-Vectorblox/VectorBlox-SDK/master/docs/VectorBloxPG.md)
- Releases: v3.1 (01 jul), v3.1.1 (11 set), v3.2 (18 nov, marcada Latest). A página não mostra o ano. v3.2: "Released the new VectorBlox 3.2.002 Core IP to Libero catalog", handbook para Libero 2026.1, Unstructured Compression (UCOMP) também no V500, modelos transformer. v3.1: IP 10 MHz mais rápido, compilador 10 a 20% mais rápido no V1000. UCOMP exige AXI de 128 bits no V1000 e 64 bits no V500 e "only supports cut models". [P-lido] [Releases](https://github.com/Microchip-Vectorblox/VectorBlox-SDK/releases)
- Recursos, VectorBlox 3.2 (total = fabric + interface; síntese no projeto PolarFire SoC Video Kit Demo): [P-lido] [docs/resource_utilization.md](https://raw.githubusercontent.com/Microchip-Vectorblox/VectorBlox-SDK/master/docs/resource_utilization.md)

| Configuração 3.2 | 4LUT total | DFF total | uSRAM | LSRAM | MATH |
|---|---|---|---|---|---|
| V250 sem compressão | 30.093 | 28.753 | 185 | 56 | 84 |
| V250 com compressão | 34.909 | 32.970 | 185 | 77 | 84 |
| V500 sem compressão | 43.925 | 42.709 | 295 | 84 | 152 |
| V500 com compressão | 50.806 | 49.305 | 295 | 108 | 152 |
| V500 UCOMP | 51.124 | 62.280 | 342 | 205 | 171 |
| V1000 sem compressão | 73.279 | 73.914 | 529 | 151 | 304 |
| V1000 com compressão | 87.590 | 86.154 | 529 | 191 | 304 |
| V1000 UCOMP | 73.704 | 98.376 | 516 | 323 | 311 |

- Press release "Microchip Advances Neural Network Implementation with VectorBlox 3.0 Accelerator SDK", 14/07/2026: suporte a redes esparsas, até 2x mais desempenho com os mesmos recursos em cargas esparsas suportadas; SDK v3.0 e CoreVectorBlox IP sem custo; licença do IP gerada junto com a licença Libero SoC Silver; SDK no GitHub. [P-trecho] [GlobeNewswire](https://www.globenewswire.com/news-release/2026/07/14/3326721/0/en/Microchip-Advances-Neural-Network-Implementation-with-VectorBlox-3-0-Accelerator-SDK.html); [Microchip](https://www.microchip.com/en-us/about/news-releases/products/microchip-advances-neural-network-implementation-with-vectorblox)
- A Microchip descreve um Matrix Processor (MXP) para camadas gerais e um MXP CNN IP para camadas convolucionais; o IP tem "multiple size configurations". [P-trecho] [página VectorBlox](https://www.microchip.com/en-us/products/fpgas-and-plds/fpga-and-soc-design-tools/vectorblox)
- Um blog de terceiros (dez/2025) descreve um soft processor RISC-V para interpretar o BLOB da rede e controlar o processador vetorial, ao lado do MXP e do acelerador CNN. [S] [kimm240.github.io](https://kimm240.github.io/posts/2025/12/vectorblox-ai-accelerator-en)

### Inferences
- Os anos das releases: v3.2 cita handbook para Libero 2026.1 e o press release do 3.0 é de 14/07/2026, então v3.2 é provavelmente de 18/11/2026. Mas v3.1 em "01 jul" seria anterior ao press release do 3.0 (14 jul). Ou o comunicado saiu depois da publicação no GitHub, ou v3.1 é de outro ano. Não resolvido.
- Não há dimensionamento automático: o usuário escolhe um de três tamanhos fixos e o compilador recebe o tamanho por `-s`. Dedução do Programmer's Guide; não vi frase negando a existência de autotuning.
- O IP é específico de PolarFire (blocos MATH, uSRAM, LSRAM) e entregue pelo catálogo do Libero. Não é Verilog portável.

### Gaps
- CoreVectorBlox IP Handbook não lido (`docs/CoreVectorBlox_IP_Handbook.pdf` no repositório): arquitetura interna oficial, fmax, fps, menor dispositivo suportado.
- Tipo de licença do SDK (`LICENSE.md`) não lido.

## 4. Lattice sensAI

### Takeaway
Os IPs CNN da Lattice são motores de cálculo programáveis: executam uma sequência de comandos com os pesos, gerada pelo Neural Network Compiler, sem processador externo. A configurabilidade é pequena (número de motores de convolução, largura de ativação, memória, interface). A pilha está ativa (sensAI 8.0; guias de dez/2025) e a linha atual é Advanced CNN (CertusPro-NX, Avant) e CNN Plus (CrossLink-NX, Certus-NX, CertusPro-NX).

### Cited Findings
- Advanced CNN Accelerator IP: "a calculation engine for Deep Neural Network with fixed point weight"; calcula convolução, pooling, batch normalization e fully connected; não precisa de processador extra; executa uma sequência de firmware com pesos gerada pelo Neural Network Compiler. Configurável: largura de ativação 16 ou 8 bits; 1 a 4 motores de convolução; caminho de dados de 64 bits (Avant-AT-E/X) ou 32 bits (Avant e CertusPro-NX); memória externa AXI4; ALU vetorial para operações por pixel. Famílias: Avant-X, Avant-E, CertusPro-NX. Licença paga por assento, perpétua ou anual (ex.: CNNADV-ACCEL-AVX-UT). Guia: FPGA-IPUG-02224 v2.3, 18/12/2025. [P-lido] [Advanced CNN Accelerator IP](https://www.latticesemi.com/Products/DesignSoftwareAndIP/IntellectualProperty/IPCore/IPCores05/Advanced-CNN-Accelerator-IP)
- CNN Plus Accelerator IP Core v1.1.0: faz o cálculo "executing sequence code with weight values which is generated by the Lattice SensAI Neural Network Compiler tool"; sem processador extra. Atributos: tipo de implementação Compact CNN ou Optimized CNN; interface AXI4 ou FIFO; ativação 16 ou 8 bits; número de blocos de memória; burst AXI 32 ou 256; modo de byte de entrada (só Compact); line buffer 512/1024/2048 (só Optimized); pares de motores de convolução (só Optimized); saída de uso geral `gpo_o` controlada por código de comando. Dispositivos: LIFCL-40, LIFCL-17, LFD2NX-40, LFD2NX-17. [P-lido] [CNN Plus Accelerator IP Core, introdução](https://radiantip.latticesemi.com/IP_Repository/extract/latticesemi.com_cnn_plus_accelerator_1.1.0/doc/introduction.html)
- Página sensAI: lista hoje só Advanced CNN (CertusPro-NX, Avant-E, Avant-X) e CNN Plus (CrossLink-NX, Certus-NX, CertusPro-NX). Brochura do sensAI Stack v8.0, 04/04/2025. Única cifra de desempenho: demo de monitoramento de motorista em Avant a "40 FPS". [P-lido] [latticesemi.com/sensAI](https://www.latticesemi.com/sensAI)
- Neural Network Compiler: compila redes de TensorFlow, Caffe e Keras para os IPs CNN e Compact CNN; simula funcionalidade e desempenho antes do hardware; analisa se a rede cabe no número de motores e na memória escolhidos; GUI e linha de comando; "Free license". Guia FPGA-UG-02052 v8.0, 18/12/2025; download do software v7.0, 22/01/2025. [P-lido] [Neural Network Compiler](https://www.latticesemi.com/Products/DesignSoftwareAndIP/AIML/NeuralNetworkCompiler)
- IPs mais antigos: CNN Accelerator IP (FPGA-IPUG-02037) para ECP5 e ECP5-5G; Compact CNN Accelerator para iCE40 UltraPlus. [P-trecho] [CNN Accelerator IP](https://media.latticesemi.com/products/designsoftwareandip/intellectualproperty/ipcore/ipcores04/cnn); [Compact CNN IP Core](https://radiantip.latticesemi.com/IP_Repository/extract/compact_cnn_accelerator_v1_0_0/doc/introduction.html)

### Inferences
- A análise de "cabe ou não cabe" do compilador é verificação, não geração: o usuário fixa motores e memória no IP e o compilador confere. Não há dimensionamento automático do IP a partir da rede. Dedução da descrição da página do compilador.
- CNN Accelerator (ECP5) e Compact CNN (iCE40 UltraPlus) saíram da página principal do sensAI; a página do Compact CNN em latticesemi.com devolveu 404. Deduzo que são legados, ainda distribuídos pelo repositório de IP do Radiant/Diamond. Não achei aviso de descontinuação.
- IPs entregues pelo catálogo do Radiant e licenciados por família: saída específica do fabricante, não Verilog portável.

### Gaps
- Tabelas de recursos (LUT/EBR/DSP), fmax e latência por camada dos guias FPGA-IPUG-02224 e do CNN Plus não lidas.
- Não confirmei se o download v7.0 do compilador é o mais recente (o guia é v8.0).

## 5. Efinix TinyML, Gowin GoAI, Achronix

### Takeaway
Nenhum dos três é gerador dataflow nem overlay CNN clássico: Efinix acelera TFLite Micro num RISC-V por instruções customizadas; Gowin GoAI é um acelerador ligado por AHB a um Cortex-M3; Achronix oferece blocos MLP endurecidos na FPGA, não um produto de inferência próprio que eu tenha encontrado.

### Cited Findings
- Efinix: plataforma "based on an open-source TensorFlow Lite for Microcontrollers (TFLite Micro) C++ library" rodando nos SoCs RISC-V Sapphire com o Efinix TinyML Accelerator, que usa "the custom instruction capabilities of the Sapphire core". Quatro estratégias: TFLite Micro puro em software; TinyML Accelerator para camadas comuns; acelerador definido pelo usuário; soquete de acelerador pré-definido ligado a DMA para pré/pós-processamento. O TinyML Generator (GUI) gera os arquivos do modelo e customiza o acelerador com "different accelerator modes and levels of parallelism". [P-lido] [efinixinc.com/solutions-tinyml](https://www.efinixinc.com/solutions-tinyml.html)
- Efinix, repositório: projetos single core (Ti60F225, Ti180J484) e multi core (Ti375C529, um acelerador por núcleo); ferramentas Efinity IDE v2026.1.132 e Efinity RISC-V Embedded Software IDE v2026.1.0.7. [P-lido] [github.com/Efinix-Inc/tinyml](https://github.com/Efinix-Inc/tinyml)
- Efinix: o acelerador liga-se ao RISC-V pela interface de instrução customizada e a um mestre AXI para DMA; modos Lite e Standard. A interface de instrução customizada tem dois registradores fonte de 32 bits, um destino de 32 bits e código de função de 10 bits. [P-trecho] [espelho do README](https://gitee.com/uesoft/tinyml); [blog Efinix 2023](https://www.efinixinc.com/blog/blog-2023-risc-v-custom-instruction.html)
- Gowin GoAI 2.0: integra o acelerador em FPGA com TensorFlow/TensorFlow Lite; alvo GW1NSR-4C (uSoC com Cortex-M3 hard); acelerador acessado por AHB; MobileNet v1.0 com latência de 162 ms no teste do fabricante; o anúncio de 2019 falava em 78x sobre um Cortex-M sozinho. [P-trecho/S] [white paper Gowin](https://www.gowinsemi.com/en/market/white_papers/39/); [Design & Reuse](https://design-reuse.com/news/46743/gowin-semiconductor-ai-acceleration-fpga.html)
- Achronix: os Speedster7t têm blocos Machine Learning Processor (MLP) endurecidos, com até 32 multiplicadores por bloco, inteiros de 4 a 24 bits, ponto flutuante incluindo bfloat16 e block floating-point, e duas memórias acopladas; 2560 blocos MLP no Speedster7t1500 segundo uma das fontes. [P-trecho] [achronix.com/mlp](https://achronix.com/mlp); [WP023](https://achronix.com/sites/default/files/docs/The_AI_Evolution_Calls_for_Adaptable_Inferencing_Platforms_WP023.pdf)

### Inferences
- Efinix: a inferência é sequenciada por software num soft-core, logo a latência é de milissegundos por quadro. Dedução da arquitetura.
- Gowin: não achei documentação posterior a 2019/2020 do GoAI nesta sessão; estado atual desconhecido.
- Achronix: o MLP é primitiva de silício, não ferramenta de rede neural. Não encontrei compilador de redes próprio da Achronix; as soluções de inferência sobre Speedster7t vêm de terceiros (lembrança minha, não conferida).

### Gaps
- Licença do repositório Efinix (`LICENSE.txt`) não lida; números de recurso e latência dos exemplos não lidos.
- Estado do Gowin GoAI em 2026 e produto de inferência atual da Achronix: não pesquisados a fundo.

## 6. Latência: ciclos a 40 MHz ou quadros em milissegundos?

### Takeaway
Nenhuma documentação lida promete latência fixa de poucos ciclos de relógio a 40 MHz. Todos os overlays (FPGA AI Suite clássica, DPU/NPU, VectorBlox, Lattice CNN, Efinix, Gowin) são orientados a quadro, com métrica em fps ou milissegundos. O único produto de fabricante que mira determinismo em dataflow é o spatial compiler da Altera, em beta, e não achei número de latência em ciclos.

### Cited Findings
- Altera: o Architecture Optimizer otimiza para "highest throughput in frames per second (fps)". [P-trecho] [Compiler Reference Manual 2024.3](https://www.intel.com/content/www/us/en/docs/programmable/768972/2024-3/generating-an-architecture-for-highest.html)
- Altera spatial: objetivo declarado é determinismo, dataflow em streaming e latência previsível. [S] [Engineering.com](https://www.engineering.com/altera-updates-fpga-ai-suite-for-edge-ai-deployment/)
- AMD DPU: busca instruções por AXI mestre e é configurado por registradores AXI; o paralelismo é medido em operações por ciclo (B512 a B4096), não em latência. [P-lido] [PG338 v4.1](https://docs.amd.com/r/en-US/pg338-dpu/Features)
- Lattice: única cifra na página do sensAI é "40 FPS" numa demo em Avant. [P-lido] [latticesemi.com/sensAI](https://www.latticesemi.com/sensAI)
- Gowin: 162 ms por inferência de MobileNet v1.0. [P-trecho] [white paper Gowin](https://www.gowinsemi.com/en/market/white_papers/39/)
- Pegadas mínimas documentadas: VectorBlox V250 sem compressão, 30.093 4LUT, 84 MATH, 56 LSRAM [P-lido] [resource_utilization.md](https://raw.githubusercontent.com/Microchip-Vectorblox/VectorBlox-SDK/master/docs/resource_utilization.md); DPUCZDX8G B512 em ZCU102, 27.893 LUTs, 78 DSPs, 73,5 BRAM [P-trecho] [PG338 v3.4 Resource Use](https://docs.amd.com/r/3.4-English/pg338-dpu/Resource-Use).

### Inferences
- Um overlay que busca instruções e pesos de memória e percorre a rede camada a camada num mesmo arranjo de PEs não consegue entregar uma resposta por amostra a 40 MHz com latência de poucos ciclos; a latência é a soma dos tempos de todas as camadas mais o acesso à memória. Dedução arquitetural a partir das descrições acima, não frase de manual.
- Para o caso de 40 MHz com latência fixa, o único candidato entre os fabricantes é o spatial compiler da Altera, e só para Agilex. Falta confirmar no manual se ele gera pipeline totalmente desenrolado com latência constante.

### Gaps
- Latência em ciclos do spatial compiler; latência por inferência oficial de VectorBlox, DPU e Lattice. Nenhuma lida.

## 7. Algum fabricante emite Verilog simples e independente de fabricante?

### Takeaway
Não encontrei nenhum. Todos os produtos são presos à família e à ferramenta do próprio fabricante; nenhuma fonte lida afirma portabilidade. A resposta é "não", mas com base em ausência de evidência e na forma de entrega, não numa frase explícita de manual.

### Cited Findings
- Altera: IP gerado para Quartus Prime Pro, com variantes "licensed IP" e "unlicensed RTL" limitada a 100.000 inferências. [P-lido] [SoC Design Example rel-26.1](https://altera-fpga.github.io/rel-26.1/ed-ai-suite/agilex5/soc/fpga_ai_suite_soc_design_example/)
- AMD: DPU/NPU são IPs do Vivado/Vitis para SoCs AMD; o NPU usa AI Engines do Versal. [P-lido] [Vitis AI 5.1](https://vitisai.docs.amd.com/en/5.1/index.html)
- Microchip: Core IP distribuído pelo catálogo do Libero; recursos medidos em primitivas PolarFire (uSRAM, LSRAM, MATH). [P-lido] [Releases](https://github.com/Microchip-Vectorblox/VectorBlox-SDK/releases)
- Lattice: IPs do repositório do Radiant, licenciados por família de dispositivo. [P-lido] [Advanced CNN Accelerator IP](https://www.latticesemi.com/Products/DesignSoftwareAndIP/IntellectualProperty/IPCore/IPCores05/Advanced-CNN-Accelerator-IP)
- Efinix: fontes e exemplos no GitHub, mas sobre o SoC Sapphire e o Efinity. [P-lido] [efinixinc.com/solutions-tinyml](https://www.efinixinc.com/solutions-tinyml.html)

### Inferences
- O termo "unlicensed RTL" da Altera indica que existe RTL entregue ao usuário, mas com contador de inferências embutido e primitivas Altera; não é Verilog neutro. Se é legível ou cifrado, não conferi.
- Efinix é o mais aberto (código no GitHub), mas depende do Sapphire e das ferramentas Efinity.

### Gaps
- Não li os termos de licença de nenhum dos IPs; cifragem (IEEE 1735) de cada um não confirmada.

## Tabela comparativa

| Produto | Forma | Configurabilidade antes da síntese | Dimensionamento automático a partir das redes | Famílias | Saída | Licença | Última versão e data | Fonte |
|---|---|---|---|---|---|---|---|---|
| Altera FPGA AI Suite | Ambos: overlay (produção) e dataflow "spatial" (beta desde 2026.1.1) | Arquivo `.arch`: `k_vector`, `c_vector`, precisão, módulos; modos multi-lane e DDR-free [P-trecho] | Sim no overlay: Architecture Optimizer gera `.arch` para máximo fps sob limites de ALM/DSP/RAM [P-trecho]; detalhes não lidos | Agilex 3, 5, 7 e Arria 10 com exemplos em 2026.1.1 [P-lido]; Cyclone 10 GX e Stratix 10 em listas até 2024.1 [P-trecho]; Cyclone V ausente | IP para Quartus Prime Pro; RTL "unlicensed" com limite; específico Altera | Paga; sem licença, 100.000 inferências por carga de bitstream [P-lido] | 2026.1.1, 30/04/2026 (possível 26.3, não confirmada) | https://altera-fpga.github.io/rel-26.1/ed-ai-suite/agilex5/soc/fpga_ai_suite_soc_design_example/ |
| AMD DPUCZDX8G (Vitis AI) | Overlay microcodificado | B512 a B4096, RAM usage, channel augmentation, depthwise, elementwise multiply, average pool, tipo de ReLU, softmax, DSP usage/cascade, UltraRAM, 1 a 4 núcleos [P-lido] | Não; escolha manual [Inf] | Zynq UltraScale+ MPSoC, Kria K26; Zynq-7000 descontinuado; nenhuma FPGA sem processador | IP Vivado; `.xmodel` com instruções | Não lida | PG338 v4.1 (23/01/2023); último refresh no Vitis AI 5.0 (ferramentas 2025.1) | https://docs.amd.com/r/en-US/pg338-dpu/Features |
| AMD DPUCVDX8G / DPUCV2DX8G | Overlay (PL + AI Engine) | Recursos de PL e número de AI Engines [P-lido, resumo] | Não [Inf] | Versal AI Core, AI Edge, Alveo V70 | IP Vitis; `.xmodel` | Não lida | PG389 v1.3 (portal: 30/09/2026); PG425 | https://xilinx.github.io/Vitis-AI/3.5/html/docs/workflow-system-integration.html |
| AMD NPU IP (Vitis AI 5.1+) | Overlay (AI Engines + PL), substitui o DPU | Variantes por número de colunas (38, 24, 16; meia coluna), várias instâncias [P-lido] | Não documentado | Versal AI Edge (VE2202/2302/2602/2802) e AI Edge Gen 2 (VEK385) | IP Vitis; "snapshot" | Não lida | 5.1 beta (produção prevista Q1 2026); "latest" em GA; docs "6.1" existem; número e data exatos não lidos | https://vitisai.docs.amd.com/en/5.1/index.html |
| Microchip VectorBlox / CoreVectorBlox | Overlay (MXP + acelerador CNN) | Três tamanhos: V250, V500, V1000; com/sem compressão; UCOMP [P-lido] | Não [Inf] | PolarFire, PolarFire SoC | Core IP do catálogo Libero; binário `.vnnx`/`.hex`/`.ucomp` | SDK e IP sem custo; licença com Libero Silver [P-trecho] | SDK 3.2, Core IP 3.2.002, 18 nov (2026 por dedução) | https://github.com/Microchip-Vectorblox/VectorBlox-SDK/releases |
| Lattice sensAI: Advanced CNN | Motor programável por sequência de comandos | 1 a 4 motores de convolução, ativação 8/16 bits, caminho 32/64 bits [P-lido] | Não; o compilador só verifica se cabe [Inf] | CertusPro-NX, Avant-E, Avant-X | IP Radiant; firmware do NN Compiler | IP pago por assento; compilador gratuito | FPGA-IPUG-02224 v2.3, 18/12/2025 | https://www.latticesemi.com/Products/DesignSoftwareAndIP/IntellectualProperty/IPCore/IPCores05/Advanced-CNN-Accelerator-IP |
| Lattice sensAI: CNN Plus (Compact/Optimized) | Motor programável por sequência de comandos | Tipo Compact ou Optimized, AXI4/FIFO, ativação 8/16, blocos de memória, line buffer, pares de motores [P-lido] | Não [Inf] | CrossLink-NX (LIFCL-17/40), Certus-NX (LFD2NX-17/40), CertusPro-NX; legados: ECP5 (CNN), iCE40 UltraPlus (Compact CNN) | IP Radiant; firmware do NN Compiler | Não lida | IP v1.1.0 (sem data); NN Compiler guia v8.0, 18/12/2025 | https://radiantip.latticesemi.com/IP_Repository/extract/latticesemi.com_cnn_plus_accelerator_1.1.0/doc/introduction.html |
| Efinix TinyML | Soft-core RISC-V + aceleradores por instrução customizada | Modos do acelerador e nível de paralelismo pelo TinyML Generator [P-lido] | Parcial: o gerador customiza o acelerador por modelo; sem busca automática documentada [Inf] | Titanium (Ti60, Ti180, Ti375) | Fontes no GitHub sobre Sapphire/Efinity | Aberta no GitHub; tipo não lido | Efinity 2026.1 no README; release não identificada | https://github.com/Efinix-Inc/tinyml |
| Gowin GoAI 2.0 | Acelerador AHB + Cortex-M3 | Não lida | Não documentado | GW1NSR-4C | Específico Gowin | Não lida | 2019/2020; estado atual desconhecido | https://www.gowinsemi.com/en/market/white_papers/39/ |
| Achronix (Speedster7t MLP) | Primitiva de silício, não ferramenta de rede | Não se aplica | Não se aplica | Speedster7t | Não se aplica | Não se aplica | Não pesquisado | https://achronix.com/mlp |
