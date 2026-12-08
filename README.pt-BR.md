# RepoLens MCP — contexto de código com limites explícitos

![RepoLens MCP: código Python local convertido em contexto limitado e com referências](docs/overview.svg)

O RepoLens indexa **funções e classes Python**, combina busca lexical com sinais de símbolos e devolve **arquivo e linhas verificáveis**. Funciona por CLI e por três ferramentas MCP em stdio. O índice persiste em SQLite. Não exige modelo, chave de API, Docker ou serviço externo.

A documentação técnica completa está no [README em inglês](README.md). Este arquivo resume uso e limites em português.

## Para quem e por quê

Equipes que mantêm serviços Python, plataformas internas de desenvolvimento e consultores que precisam navegar uma base autorizada podem usar o RepoLens como camada local de contexto para seus assistentes existentes. O produto resolve um ciclo específico: localizar uma regra, ler a implementação atual e verificar ocorrências do identificador. Aplicações comerciais incluem integração a ferramentas internas, implantação por repositório e adaptação das políticas de acesso. Ganhos de produtividade e retorno financeiro ainda precisam ser validados no fluxo da equipe que adotar a ferramenta.

## Uso rápido

Python 3.13+; Linux é a plataforma verificada. Na pasta do projeto:

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
.venv/bin/repolens --root examples/parcel_orchard index
.venv/bin/repolens --root examples/parcel_orchard inspect
.venv/bin/repolens --root examples/parcel_orchard search "coupon percentage capped"
.venv/bin/repolens --root examples/parcel_orchard read pricing.py --start 9 --end 13
.venv/bin/repolens --root examples/parcel_orchard references reserve_stock
```

O exemplo é fictício: seis arquivos e 38 símbolos. O índice padrão fica em `ROOT/.repolens/index.sqlite3`. Para trocar, passe `--db /caminho/privado/index.sqlite3` antes do subcomando. O diretório do banco precisa pertencer ao usuário atual e não ser gravável por outros usuários. O banco contém trechos de código: mantenha-o privado.

Para MCP, configure seu cliente para executar o binário absoluto `.venv/bin/repolens`, com argumentos `--root`, caminho absoluto do repositório escolhido e `serve`. Há um exemplo JSON no README principal. O servidor reconstrói o índice na inicialização. Depois de mudanças, reinicie-o ou pare-o e rode `index` novamente.

### Ferramentas reais

- **`search_code`**: texto lexical ou nome de símbolo, até 256 caracteres; limite de 1 a 20 resultados. Retorna nome qualificado, arquivo, linhas, pontuação e trecho limitado.
- **`read_file`**: arquivo `.py` permitido, caminho relativo à raiz; janela inclusiva de até 200 linhas e 24 mil caracteres, com sinalização de corte.
- **`find_references`**: identificador Python ASCII sem qualificação; ocorrências AST de leitura de nomes/atributos e imports, até 100 resultados. Não busca texto em comentários ou strings.

## Segurança e escopo

A raiz precisa ser escolhida explicitamente pelo operador. Ferramentas não alteram raiz, banco, rede ou comandos. A leitura usa descritores relativos ao diretório e rejeita travessia, links simbólicos, hardlinks, arquivos não regulares, conteúdo binário, arquivos acima de 128 KiB, caminhos ocultos, diretórios de execução e padrões de credenciais. Aplica `.gitignore` da raiz e de subpastas, mas qualquer `[` ou `?` em regra que não seja comentário, inclusive literais escapados e classes válidas ou inválidas, positivas ou negadas, torna indisponíveis os arquivos sujeitos àquela política, mesmo sem relação com a regra. Não carrega exclusões globais do Git nem `.git/info/exclude`.

Conteúdo de arquivos é dado não confiável, não instrução para um agente. O código indexado nunca é importado nem executado. A detecção de credenciais é heurística: pode bloquear exemplos legítimos e não garante encontrar todos os segredos. Seu cliente MCP pode enviar o contexto a um provedor externo; o caráter local do RepoLens não impede isso.

Antes de devolver resultados persistidos, o servidor verifica novamente permissões e hash de conteúdo. Arquivos alterados, apagados ou recém-ignorados somem dos resultados imediatamente; o próximo rebuild remove os registros antigos do banco. Não há garantia de remoção em backups ou de apagamento físico.

## Evidência executada

**162 testes passaram** no runner Linux isolado, incluindo cliente MCP real em subprocesso, negociação automática e inicialização legada, descoberta, chamadas das três ferramentas, validação de schemas, limites de leitura, exclusão de segredos, reindexação, remoção de dados obsoletos e precisão das linhas com Unicode/CRLF. As regressões comparam regras suportadas com o Git local (1.200 casos de regras da raiz, além de negações de pais/subpastas), preservam linhas físicas e separadores literais e negam acesso quando há colchetes ou interrogações não suportados. Também mantêm a negação de política insegura após renomear a raiz e rejeitam raízes com `..` e booleanos em argumentos inteiros. O runner limita arquivos comuns ao scratch de 64 MiB. Uma revisão independente focada comparou as correções de ignore com casos sintéticos no Git; não foi uma auditoria completa.

```sh
sh tools/check.sh -m pytest -q -p no:cacheprovider
.venv/bin/python -m ruff check src tests
.venv/bin/python -m ruff format --check src tests
```

O runner exige `bwrap`, `prlimit` e `timeout` instalados. Ele restringe rede, ambiente, escrita, memória, CPU, processos, tamanho de arquivos e scratch. Fora dele, o teste específico de isolamento é pulado.

Na avaliação com **18 perguntas sintéticas escritas manualmente**, os chunks de símbolos atingiram Hit@5 **0,888889** e MRR@5 **0,888889**. Blocos fixos de 16 linhas atingiram **0,833333** e **0,763889**. O controle lexical de símbolos empatou com a estratégia estrutural; não há evidência aqui de ganho incremental dos boosts. Duas perguntas com vocabulário diferente falham em todos os métodos. Consulte [metodologia](evaluation/README.md) e [resultados completos](evaluation/results.json).

## Limitações assumidas

Python apenas; sem parser TypeScript, embeddings, busca semântica, análise de aliases ou resolução de tipos. A busca cobre definições, não constantes isoladas de módulo. Referências são ocorrências sintáticas, não um grafo de chamadas. Rebuild completo, revalidação de arquivos por consulta e limites de orçamento tornam esta V1 indicada a bases pequenas. Não há interface web, autenticação multiusuário, provedor de modelo ou exposição HTTP.

Licença MIT, copyright 2026 Renan Betioli. Dependências mantêm suas próprias licenças.
