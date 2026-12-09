# MARKYS OFFLINE 0.6 — Atualização da instalação existente

Esta variante é totalmente local. Não usa PostgreSQL, Render ou serviços de rede.
A branch `expansao-modulos` permanece intocada; a distribuição é exclusiva da
branch `atualizacao-offline`.

## Antes de atualizar

1. Feche completamente o aplicativo MARKYS.
2. Copie os arquivos `%LOCALAPPDATA%\\MARKYS\\markys_folgas.db`,
   `%LOCALAPPDATA%\\MARKYS\\.env` e `%LOCALAPPDATA%\\MARKYS\\unit.json`
   para um local seguro. Faça isso manualmente.
3. Execute o novo instalador **na mesma conta do Windows** que utiliza o MARKYS.
4. Após instalar, entre com as **mesmas credenciais** e confira os funcionários,
   históricos, créditos, saldos, férias, licenças e documentos.

O instalador preserva o mesmo AppId e pasta de dados da versão anterior.
Os novos módulos criam somente tabelas adicionais, sem excluir registros.
O banco SQLite e o arquivo de configuração ficam fora da pasta de instalação.

## Novos módulos

- Férias: períodos, reservas, usufruto, saldos e listagem.
- Licenças: data do documento, período, tipo, retorno previsto.
- Calendário: aniversários, folgas, férias, licenças e lembretes.
- Relatórios: consultas e boletins em PDF.
- Documentos: catálogo de referências **sem anexar arquivos**.
- Folgas: seleção de vários dias, inclusive meia folga.

O acesso continua com a autenticação original da versão offline.
Não há seleção de multiunidades nem sincronização online.

## Download

Abra a aba **Actions** do GitHub, escolha **MARKYS Offline - Testes e Instalador Windows**
e abra a última execução com sucesso da branch `atualizacao-offline`.
Baixe o artefato **MARKYS-OFFLINE-Setup** e extraia o instalador .exe.

A compilação ocorre no GitHub Actions em um runner Windows. A execução
só disponibiliza o instalador se os testes e o smoke test do .exe passarem.
