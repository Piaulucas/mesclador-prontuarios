# Área de trabalho

Área de trabalho local com Início, Auditoria e menu Ferramentas. Em Mesclar prontuário, é possível montar, um a um, os prontuários que acompanham o faturamento de remoções em UTI móvel: junta as folhas escaneadas (PDF/JPEG/PNG) na ordem certa, busca o nome do paciente na planilha de faturamento pelo Nº da remoção e salva o PDF com o nome e na pasta corretos. A barra superior dá acesso a **Início**, **Auditoria** e **Ferramentas** (Mesclar prontuário, Converter em JPG e Editor de imagem).

![Tela de mesclar prontuário](docs/tela.png)
_Dados fictícios._

## O problema

Na auditoria de faturamento, cada remoção precisa de um prontuário em PDF nomeado como `04 - NOME DO PACIENTE.pdf` e arquivado na pasta do mês, separado por tipo de remoção (adulto/pediátrico ou neonatal). As folhas chegam escaneadas separadamente, em formatos misturados, com nomes de arquivo sem padrão.

O fluxo manual era: baixar as folhas em `.zip`, extrair, enviar para um site de mesclagem online, baixar o resultado, renomear consultando a planilha e mover para a pasta certa. Além de lento, isso enviava **dados de saúde de pacientes para um serviço de terceiros**.

## Mesclar prontuário

Abra **Ferramentas → Mesclar prontuário** ou acesse `/mesclar`. A Início (`/`) mostra o andamento do mês num anel, uma caixa por empresa (com os contadores de atrasadas, reenviadas e sem escanear) e as Pendências, sem nomes de pacientes. Clicar na caixa de uma empresa começa a contar o tempo de Auditoria dela e abre a Auditoria já nela.

## O que a ferramenta faz

- Arrastar o **.zip baixado**, a **pasta** extraída ou os arquivos soltos; as folhas entram em ordem natural (`pag2` antes de `pag10`) e o lixo do macOS (`__MACOSX`, `.DS_Store`) é ignorado
- Reconhecer Formulário, BDV e FDR pelo nome do arquivo e sugerir a ordem da SESAB; a ordem final é sempre do usuário
- Reordenar arrastando os cartões, girar folhas escaneadas de lado, remover folhas; PDFs com várias páginas são separados em um cartão por página
- Ver a ordem inteira do PDF numa linha de fichas numeradas acima das folhas; clicar numa ficha abre a folha grande
- Abrir a folha grande (clique na miniatura ou 🔍): os ajustes ficam ao lado dela (brilho, contraste, realçar escrita, girar, **Aplicar a todas** e **Restaurar esta página**) e a prévia grande mostra o efeito enquanto você mexe; setas do teclado ou da tela trocam de folha e Esc fecha
- Só as folhas ajustadas viram imagem no PDF final, as demais entram sem alteração
- O botão **Mesclar e salvar** fica numa barra fixa no rodapé, com o caminho final e o que ainda falta preencher
- Escolher o tipo configurado e digitar o Nº da remoção → o nome vem da aba certa da planilha `.xlsx` (a numeração recomeça em cada aba)
- Os tipos ADULTO-PED COVID e NEONATAL COVID aparecem quando configurados em `config.toml` (veja `config.example.toml`).
- Quando o .zip ou a pasta tem o nome do paciente, sugerir tipo, Nº e nome a partir da planilha; se houver mais de uma remoção com esse nome, você escolhe a correta
- Se o zip ou a pasta não identifica o paciente, usar nomes concordantes dos arquivos para sugerir a remoção quando ela existir na planilha
- Pré-seleciona a planilha do mês escolhido (pelo mês/ano no caminho do arquivo) e ignora versões antigas/backups
- Você escolhe a pasta principal no seletor nativo do macOS; o app usa a subpasta do tipo (`ADULTO…` / `NEO…`) e a cria se não existir
- Nº com 2 dígitos (`04`, `05`, `10`) para a ordenação ficar certa
- Mostra o caminho final antes de salvar e não sobrescreve sem confirmação
- Confere o nome: quando o zip ou a pasta vem com o nome do paciente, o app compara com o nome da planilha; se não bater, mostra um aviso e pede confirmação ao salvar (zips genéricos `drive-download-…` não são conferidos)
- Roda **só no computador** (`127.0.0.1`): nenhum arquivo sai da máquina, sem dependência de internet

## Converter em JPG

![Tela Converter em JPG](docs/conversor.png)
_Dados fictícios._

Quando a folha escaneada está escura ou difícil de ler, a tela **Converter em JPG** transforma as páginas em imagens ajustáveis. O uso típico: converter, ajustar a legibilidade e voltar pela tela de mesclar para montar o PDF.

- Aceita **PDF**, **.zip**, **pasta** ou imagens; cada página vira um cartão
- Ajustes **por página** (brilho, contraste e realçar escrita) ao lado da página escolhida, no próprio cartão; **Aplicar a todas** copia os ajustes da página selecionada para as demais e **Restaurar esta página** desfaz os ajustes dela
- Ampliar a página com 🔍 (com os mesmos ajustes ao lado da prévia grande), girar e remover
- O nome da pasta de saída só é pedido quando já há páginas, na barra de exportação do rodapé
- Exporta para `Downloads/<nome>/<nome> - 01.jpg…` em 200 DPI, sem sobrescrever (se a pasta já existir, cria `<nome> (2)`), com o botão **Mostrar no Finder**

## Editor de imagem

Editor avulso para fotos e escaneados (por exemplo, tirar o fundo branco de um **carimbo** ou **assinatura**, ou cobrir uma anotação feita por engano numa folha). O original nunca muda: cada edição entra no **Histórico** e pode ser desfeita (⌘Z) e refeita (⇧⌘Z).

- **Abrir:** arraste ou escolha JPG, PNG, TIFF, HEIC, PDF ou .zip, ou cole uma imagem com ⌘V. PDF e .zip abrem todas as páginas, com as miniaturas à esquerda; clique numa miniatura para editar a página (cada uma tem o próprio histórico; ‹ › ou PageUp/PageDown trocam). Imagens grandes são reduzidas a 2400 px no lado maior
- **Vista:** rolar sobre a imagem dá zoom no ponto do mouse; **Ctrl + clique e arrastar** move a vista
- **Layout tipo Pré-visualização:** com o arquivo aberto, o editor ocupa a tela. As ferramentas ficam na barra de cima e as opções da ferramenta logo abaixo; as miniaturas das páginas ficam à esquerda (▤ esconde); **Ajustes** abre à direita as caixas Limpar imagem, Girar e endireitar, Melhorar, Filtros e Histórico; **Salvar** (⌘S) abre um painel pequeno com nome e formato. O app lembra o que ficou aberto
- **Seleção (S):** arraste um retângulo; depois, arrastar por dentro move o que está selecionado e puxar uma alça estica o conteúdo (só para um lado, se quiser), como no Pré-visualização; **Delete** apaga (fica transparente), **⌘C** copia, **⌘X** recorta, **⌘V** cola e **⌘A** seleciona tudo. A colagem chega solta: arraste para posicionar, ajuste o tamanho e fixe com **Enter** (Esc cancela). O ⌘V também cola imagens copiadas de outros apps
- **Borracha (E):** cobre com a cor escolhida (branco por padrão); **Escolher cor** mostra uma lupa no cursor e copia a cor de um ponto da imagem, por exemplo o papel ao lado da anotação
- **Pincel (P)** e, na caixa **Limpar imagem**, **Borracha transparente** e **Restaurar (R)**, que traz de volta o que foi apagado, coberto ou tirado com o fundo. O tamanho muda pela barra, com um círculo de prévia na imagem
- **Texto (T):** clique na imagem e escreva na caixa que aparece ali. Formate com fonte (Arial, Times, Courier), tamanho, cor, negrito (⌘B), itálico (⌘I) e alinhamento; a alça da direita muda a largura da caixa (para centralizar). Arraste pela alça azul para mover e ponha com **⌘Enter** ou **Pôr texto**. Clicar num texto já posto o reabre para editar ou mover (apagar tudo o remove). **Copiar caixa** (ou ⌘C na caixa sem nada marcado) e **⌘V** colam o texto em outra página, no mesmo lugar
- **Recortar (C), girar 90°, espelhar e endireitar** (ângulo livre com grade)
- **Remover fundo branco** (em Limpar imagem): o papel some mesmo com sombra de foto; ajuste sensibilidade, suavidade das bordas, limpeza de pontinhos e cor da tinta, com prévia antes de aplicar
- **Melhorar** (brilho, contraste, saturação, nitidez) e **Filtros** (preto e branco, documento, inverter, desfocar)
- **Salvar** em `Downloads/<nome>.png` (transparente), `.jpg` (fundo branco) ou `.pdf`, sem sobrescrever (cria `<nome> (2)`), com opção de recortar as sobras transparentes, e **Mostrar no Finder**. Com várias páginas: uma pasta `Downloads/<nome>/` com `página 01.jpg`, `página 02.jpg`… ou um PDF com todas

## Auditoria

Na barra superior, **Auditoria** mostra o andamento do mês. Escolha o mês e a empresa na fileira do topo (**Todas** junta as empresas num só quadro); **Ler de novo** atualiza a leitura das planilhas e pastas configuradas. As pendências ficam em colunas por situação: **Falta escanear**, **Reenviado · conferir**, **Pode avisar** e **Aguardando reenvio**; com 15 ou mais, cada coluna mostra primeiro as 5 mais atrasadas e um **ver todas**. Sem linha na planilha e inconsistências ficam no rodapé. Para registrar um aviso, clique em **Avisei a equipe** no cartão e informe a data; a nota é opcional. O prazo começa no último aviso registrado. Quando a equipe reenvia um arquivo após o aviso, o cartão vai para **Reenviado · conferir** com a data; se a correção for parcial, **Parcial, reenviei** registra um novo aviso. Os registros ficam em `[auditoria].pasta_registros`, fora das planilhas e pastas das empresas. Para ler scanners, instale o Google Drive para desktop, crie atalhos para as pastas compartilhadas no Meu Drive e configure a raiz e o formato de cada empresa em `[auditoria.scanners]`. O app lê apenas nomes e datas de modificação, sem abrir os arquivos.

## Horas

Na aba **Horas**, inicie e pare sessões manuais com tipo, tarefa opcional e empresa opcional. Iniciar outra sessão encerra a anterior. A tela mostra totais do dia, da semana (segunda a domingo) e do mês; o indicador da barra acompanha a sessão em qualquer aba. Os registros ficam no mesmo SQLite de `[trabalho].arquivo`, sem dados de pacientes.

## Pendências: faturas, glosas e notas fiscais

A aba **Pendências** (`/pendencias/`) acompanha cada fatura pelo mês da competência:
envio da fatura → ofício de glosa → recurso (ou “Não vou recorrer”) → resposta do recurso.
No topo ficam os totais em R$ (a receber, recebido, em disputa, recuperado nos recursos),
depois um bloco por empresa (abre e fecha; o estado fica lembrado) e os quadros de Glosas
(aguardando ofício → prazo do recurso → aguardando resposta → encerradas) e de Notas fiscais
(a solicitar → solicitada → emitida · a receber → paga). Os formulários abrem só ao clicar.

- **Prazo de envio:** a fatura de cada competência vence no dia 5 do mês seguinte (dia fixo,
  `[prazos].fatura_dia`) e aparece como pendência até ter a data de envio registrada.
- **Glosa:** um ofício por fatura, com data e valor glosado. O recurso tem data e valor
  (até o glosado); a resposta tem data e valor acatado (até o recursado). O prazo do recurso
  conta da chegada do ofício (`[prazos].glosa_dias`, 60 por padrão). Em caso raro, “Novo recurso”
  guarda o recurso anterior e a resposta dele no histórico.
- **NF:** a NF principal nasce com a fatura e passa a valer apresentado − glosado quando chega o
  ofício; o valor acatado vira uma “NF do recurso”. Cada NF guarda as datas de solicitação,
  emissão e pagamento.
- Valores em centavos no banco. Tudo é somado pela competência da fatura, nunca pela data do pagamento.

Os registros ficam no SQLite indicado em `[trabalho].arquivo`. Ao abrir um banco da versão
anterior, o app faz antes uma cópia `trabalho.db.v1-AAAAMMDD-HHMMSS.bak` na mesma pasta e migra
tudo numa transação. Glosas antigas ficam com “valor não informado” até serem completadas.
Não registre nomes de pacientes.

## Calculadora de horas

O botão “⏱ Calcular horas” fica no canto de todas as telas e abre um balão com início e fim:

- **só os horários**: dá a diferença curta; se o fim for menor que o início, considera que passou da meia-noite (22:00 → 06:00 = 8h 00min);
- **com as datas**: a diferença passa de 24h e atravessa vários dias (28/11 22:15 → 30/11 06:45 = 32h 30min, ou 1 dia 8h 30min). Com só uma data, ela vale para as duas pontas.

O resultado aparece em horas e minutos, em HH:MM (com “Copiar HH:MM”) e em horas decimais. Os campos e o balão aberto ficam lembrados ao trocar de tela; Esc fecha. O cálculo é feito em `mesclador/calculadora.py` (`POST /calculadora/`).

O antigo painel de Tarefas saiu da tela. As tarefas já gravadas continuam no banco, e o contador de horas segue na aba **Horas**.

## Decisões de projeto

| Decisão                                           | Motivo                                                                                                                    |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| Um prontuário por vez, não em lote                | A ordem das folhas e a escolha do que entra dependem da auditoria humana; automatizar isso esconderia erros               |
| App web local (Flask) em vez de interface desktop | Arrastar e soltar e miniaturas saem prontos no navegador; nenhuma biblioteca externa de front-end, então funciona offline |
| `.gitignore` bloqueia PDF, imagens e planilhas    | Evita que um prontuário real seja versionado por engano                                                                   |
| Não sobrescreve e mostra a prévia do caminho      | Um arquivo com nome errado vira glosa                                                                                     |
| Ajustes só na página inteira                      | Melhora a legibilidade sem alterar o conteúdo registrado no prontuário; não há ferramenta para apagar ou editar trechos   |
| Conferência de nome avisa, não bloqueia           | O nome da pasta no Drive pode estar abreviado ou escrito diferente; a decisão final é de quem audita                      |
| Ordem SESAB sugerida por lote                      | Os nomes ajudam a organizar as fichas-base, mas o usuário pode ajustar a ordem antes de salvar                             |

## Instalação

Requer Python 3.9+.

```bash
git clone https://github.com/Piaulucas/mesclador-prontuarios.git
cd mesclador-prontuarios
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp config.example.toml config.toml   # edite caminhos, empresas e colunas da planilha
```

## Uso

```bash
python3 -m mesclador
```

O navegador abre a Início em `http://127.0.0.1:5050/`. Para encerrar, use o botão **Encerrar o app** na barra superior (`Ctrl+C` continua valendo quando aberto pelo terminal).
Se o app já estiver aberto e o código da pasta tiver mudado (ex.: depois de atualizar o projeto), abrir de novo pelo ícone ou pelo comando encerra o app antigo e abre o novo; se o código for o mesmo, só mostra a janela que já existe.

Na tela **Mesclar prontuário** (`/mesclar`):

1. Escolha empresa e mês (a planilha do mês é selecionada sozinha)
2. Escolha a pasta principal do mês (fica lembrada por empresa e mês)
3. Arraste o .zip do Drive (ou a pasta, ou os arquivos) e confira a ordem
4. Confira o tipo, Nº e nome sugeridos; se o Nº não vier sugerido, escolha o tipo, digite o Nº e pressione Enter
5. `⌘ Enter` (ou o botão) para mesclar e salvar

### Abrir com um ícone (macOS)

Para não precisar do Terminal no dia a dia, crie o ícone uma vez:

```bash
bash macos/criar_app.sh
```

Isso gera `~/Applications/Área de trabalho.app`; arraste-o para o Dock. O ícone abre o app em segundo plano e, se ele já estiver aberto, só mostra a janela de novo. Para fechar, use o botão **Encerrar o app** na tela. O registro de execução fica em `~/Library/Logs/mesclador.log`. Se a pasta do projeto mudar de lugar, rode o script de novo.

## Configuração

Tudo fica em `config.toml` (veja os comentários em [`config.example.toml`](config.example.toml)):

- `pasta_inicial`: onde o seletor de pasta abre na primeira vez
- `mes_inicial`: primeiro mês de uso; meses anteriores ficam bloqueados
- `[empresas]`: pasta de planilhas de cada empresa (vazio = digitar o nome à mão)
- `[abas."..."]`: nomes possíveis da aba, letras das colunas de Nº e nome, primeira linha de dados e a palavra que identifica a subpasta de destino

O logo é opcional e fica em `mesclador/static/logo-local.svg` (ou `.png`).
Esse arquivo é local e não é versionado.

## Estrutura

```
mesclador/
  config.py     leitura do config.toml
  planilha.py   listar, ler e buscar na planilha de faturamento
  pdfs.py       miniaturas, conversão de imagem e mesclagem
  horas.py      contador manual de horas
  conversor.py  tela Converter em JPG
  imagens.py    renderização de páginas e ajustes de imagem
  navegador.py  focar/fechar a aba no Chrome/Safari
  seletor.py    seletor de pastas nativo do macOS
  web.py        rotas Flask
  templates/    interface (HTML/CSS/JS sem dependências externas)
    base.html       barra superior e JS comum
    inicio.html     Início: contagens e links para a Auditoria
    index.html      tela de mesclar (/mesclar)
    converter.html  tela Converter em JPG
    _ferramentas.css, _ampliada.html  estilo e folha ampliada comuns às duas telas
  static/ampliada.js  folha ampliada com os ajustes ao lado (Mesclar e Converter)
    painel.html     Auditoria
macos/          ícone e scripts da Área de trabalho.app
tests/          testes com dados fictícios
CLAUDE.md       regras para agentes
```

## Testes

```bash
pip install -r requirements-dev.txt
pytest
```

## Licença

MIT
