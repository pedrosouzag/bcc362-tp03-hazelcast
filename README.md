# BCC362 · TP3 · Replicação e tolerância a falhas com Hazelcast

Trabalho prático 3 de Sistemas Distribuídos (UFOP, Prof. Joubert Lima). Grupo: Pedro Souza, Matheus Cardoso e David Cristian.

No TP2 o problema era garantir que só um processo por vez usasse o recurso R. No TP3, R passa a ser um dado guardado e replicado, e o sistema tem que continuar correto quando um dos servidores que guardam esse dado cai. Seguimos a trilha B3 e a família de falhas F2 do [enunciado do TP3](https://docs.google.com/document/d/1brJz4eT_OHCYH1qLgmwieLMsXmCMrIEnNvxXNSf4/edit).

O sistema garante três coisas, inclusive com um Store caindo no pior momento:

1. **Nada confirmado se perde.** Se o cliente recebeu `COMMITTED`, o pedido está na lista final dos três Stores.
2. **Nada é contado duas vezes.** O cliente reenvia com o mesmo número, e o Store não grava um número que já tem.
3. **Um Sync por vez em cada R.** Cada recurso tem o seu `FencedLock`, e o observador confere que nunca houve dois Syncs dentro do mesmo R.

## Sumário

- [Arquitetura](#arquitetura)
- [Como rodar](#como-rodar)
- [Painel web](#painel-web)
- [Como funciona um pedido](#como-funciona-um-pedido)
- [Pedidos com dois Rs](#pedidos-com-dois-rs)
- [Observador](#observador)
- [Testes de queda](#testes-de-queda)
- [Como os resultados são conferidos](#como-os-resultados-são-conferidos)
- [Resultados](#resultados)
- [O que COMMITTED garante e limitações](#o-que-committed-garante-e-limitações)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Referências](#referências)

## Arquitetura

São 14 processos Java na mesma máquina, todos criados a partir do mesmo `Main`:

```
 Cliente 1..5 ──TCP 6001..6005──► Sync 1..5 ──────────────► Store 1..3
 (10 pedidos cada,                (cluster tp3-sync,         (cluster tp3-store,
  reenvia com o                    portas 5701..5705,         portas 5801..5803,
  mesmo número)                    CP Subsystem com 5         IMap "recursos" com
                                   membros, 1 FencedLock      R1..R5 e 2 backups
                                   por R)                     síncronos)
                                      │
                                      └──TCP 7000──► Observador (conta quem está em cada R)
```

| Processo | Quantidade | Papel |
| --- | --- | --- |
| Cliente | 5 | Manda 10 pedidos `WRITE <id>` ao seu Sync. Espera até 4 s pela resposta e, se não vier, espera 300 ms e reenvia o mesmo id, até 8 tentativas. |
| Cluster Sync | 5 | Membro do cluster `tp3-sync` (locks) e cliente do cluster `tp3-store` (dados). Para cada pedido: pega o lock do R, grava no Store, solta o lock e responde `COMMITTED`. |
| Cluster Store | 3 | Membros do cluster `tp3-store`. Guardam o `IMap` `recursos`, com 17 partições, 2 backups síncronos, 0 assíncronos e `readBackupData` ligado. |
| Observador | 1 | Processo sem Hazelcast. Recebe `BEGIN`/`END` de cada Sync e conta quantos estão dentro de cada R. |

Cada chave R1 a R5 guarda o histórico de ids gravados, separados por vírgula (ex.: `5-1,4-2,3-3,2-4,1-5`). O contador do recurso é o tamanho desse histórico. O id `1-5` quer dizer "quinto pedido do cliente 1".

## Como rodar

### Requisitos

- JDK 21 (o código usa `switch` com `->` e `var`).
- Python 3.9 ou mais novo.
- Hazelcast 5.4.0, que já está em `lib/`.
- Portas livres: 5701–5705, 5801–5803, 6001–6005, 7000 (observador) e 8362 (painel).
- O painel usa grupos de processos POSIX para parar uma rodada. Rode em Linux, macOS ou WSL. No Windows, use o WSL.

Todos os comandos rodam na raiz do repositório.

### Pelo painel (recomendado)

```sh
javac -encoding UTF-8 -cp "lib/*" -d bin src/*.java
python3 scripts/painel.py
```

Abra http://127.0.0.1:8362 no navegador. Pelo painel dá para compilar, testar, rodar todos os cenários e ver os resultados explicados. Para desligar, aperte Ctrl+C no terminal. Detalhes em [Painel web](#painel-web).

### Pelo terminal

```sh
javac -encoding UTF-8 -cp "lib/*" -d bin src/*.java
python3 scripts/testar.py
python3 scripts/executar.py 5 3 normal ocioso recebido propagacao
python3 scripts/verificar.py rodadas
python3 scripts/pares.py
python3 scripts/experimentos.py
```

| Script | O que faz |
| --- | --- |
| `testar.py` | Testes do verificador com dados montados à mão. Termina com `Testes concluidos`. |
| `executar.py 5 N cenários...` | Carga principal: um R por pedido, 2 backups síncronos. O `5` é o número de recursos. `N` é quantas vezes cada cenário roda. Cada rodada sobe os 14 processos do zero. |
| `verificar.py rodadas` | Confere as rodadas de um R por pedido e imprime uma linha CSV por rodada. Pula as rodadas de pares, que têm conferência própria. |
| `pares.py` | Dois ensaios com dois Rs por pedido: um normal e um em que o Sync é interrompido entre as duas escritas do `1-5`. |
| `experimentos.py` | Queda do dono do R5 sem backup e com 2 backups síncronos. |
| `painel.py` | Sobe o painel web na porta 8362 (`PAINEL_PORTA` muda a porta). |
| `graficos.py` | Gera a página de gráficos antiga em `resultados/graficos.html` a partir de um CSV. |

As rodadas novas ficam em `rodadas/`. Uma rodada com o mesmo nome não pode ser repetida enquanto a pasta existir: mova `rodadas/` antes de repetir, ou use o botão Arquivar rodadas do painel, que move para `laboratorio/`. As duas pastas são ignoradas pelo git. Rode um script por vez, porque todos usam as mesmas portas.

## Painel web

O painel (`scripts/painel.py` e `scripts/painel.html`) é um servidor HTTP local, só com a biblioteca padrão do Python. Ele chama os mesmos scripts do terminal e só lê os arquivos das rodadas. Nada em `resultados/` é alterado.

A lateral tem os controles:

1. **Preparar:** Compilar, Testar verificador e Arquivar rodadas.
2. **Rodar cenários de queda:** escolha um ou mais cenários, 1 a 3 repetições, e clique em Rodar.
3. **Outros testes:** pedidos com dois Rs, sem backup × dois backups e o botão Parar. Parar manda Ctrl+C ao script, que encerra os processos Java da rodada. Uma rodada parada no meio fica sem as leituras finais e aparece como "não dá para avaliar".
4. **Rodadas:** lista das rodadas de agora, das arquivadas e das gravadas em `resultados/`.

A área principal tem quatro abas:

| Aba | O que mostra |
| --- | --- |
| Visão geral | Todas as rodadas de uma pasta em tabela, com totais de confirmados, reenvios, perdas e repetidos e um selo por rodada. |
| Rodada | Veredito da rodada, números de correção e de tempo, resumo do observador, uma explicação em palavras do que os números querem dizer, a história do pedido `1-5` contada por cada processo, o que cada R guardou no fim (com o `1-5` em destaque) e os logs brutos com filtro. |
| Saída ao vivo | A rodada em andamento: fase (subindo, cluster pronto, falha preparada, carga, Store voltando, conferindo cópias, concluída), estado de cada processo (subindo, pronto, armado, caiu), progresso de cada cliente de 0 a 10, quem está dentro de cada R segundo o observador e os acontecimentos dos logs traduzidos. O texto bruto do terminal fica recolhido no fim. |
| Como ler os resultados | Guia fixo: as três garantias, os cenários e o significado de cada número. |

## Como funciona um pedido

1. O cliente manda `WRITE 1-5` ao Sync 1.
2. O Sync decide o R pela conta `(cliente + sequência - 2) % 5 + 1`. A conta é fixa, então o reenvio cai sempre no mesmo R. O `1-5` vai para o R5.
3. O Sync pega o `FencedLock` do R5 (`lockAndGetFence`) e avisa `BEGIN R5 1-5` ao observador.
4. O Sync chama `executeOnKey("R5", new Atualizacao("1-5"))`. O Hazelcast manda esse `EntryProcessor` para o dono da partição do R5.
5. No dono, `Atualizacao` procura `1-5` no histórico. Se não achar, acrescenta e imprime `APLICADO`. Se achar, imprime `REPETIDO` e devolve a posição que já existia. O mesmo código roda nos backups (`getBackupProcessor`, com `copia=true`).
6. O Hazelcast espera os 2 backups confirmarem e devolve a posição ao Sync.
7. O Sync avisa `END R5 1-5`, solta o lock e responde `COMMITTED 1-5`.

Se qualquer passo falhar, o Sync fecha a conexão sem `COMMITTED`. O cliente reenvia o mesmo id, e o passo 5 impede que ele seja gravado duas vezes.

## Pedidos com dois Rs

No modo em par (`PEDIDOS_EM_PAR=1`), o cliente manda `WRITE <id> R1 R2` ou `WRITE <id> R2 R1`. Os clientes usam as duas ordens sobre os mesmos locks de propósito, o que daria deadlock se cada Sync travasse na ordem do pedido.

`escrever_par` evita isso com ordem global: pega sempre primeiro o lock de menor número (`Math.min`), depois o maior, e solta em ordem inversa com `finally` aninhados. Com os dois locks na mão, grava nos dois Rs e só então responde `COMMITTED`.

As escritas são atômicas por chave, não entre as duas chaves. Se a conexão cair entre elas, o reenvio do mesmo id aplica só o que faltou: o primeiro R responde `REPETIDO` e o segundo grava. É o que testa o ensaio de interrupção (`INTERROMPER_PAR=1`), em que o Sync lança um erro depois da primeira escrita do `1-5`. Se o cliente desistir depois da primeira escrita, o pedido fica parcial.

## Observador

O observador (`src/Observador.java`, `Main observador`, porta 7000) prova a exclusão mútua por recurso, como no TP2, agora com um lock por R.

- O `executar.py` sobe o observador antes dos Syncs.
- Cada Sync avisa `BEGIN R5 1-5` logo depois de pegar o lock de um R e `END R5 1-5` logo antes de soltar, nos pedidos simples e nos pares (dois `BEGIN` e dois `END`).
- O Sync espera o `OK` do observador antes de seguir. Assim o `END` sempre chega antes de outro Sync conseguir o mesmo lock, e não aparece sobreposição falsa.
- O observador responde `OK` a tudo: não autoriza nem bloqueia ninguém, só conta. Se dois Syncs estiverem no mesmo R ao mesmo tempo, imprime `VIOLACAO`.
- No fim da rodada, imprime:

  ```
  RESUMO entradas=60 saidas=60 maximo_por_r=1 rs_ao_mesmo_tempo=5 sobreposicoes=0 erros=0
  ```

  `maximo_por_r=1` e `sobreposicoes=0` confirmam a exclusão mútua em cada R. `rs_ao_mesmo_tempo` acima de 1 mostra que Rs diferentes são escritos em paralelo, que é a vantagem de ter um lock por recurso.

O `verificar.py` acrescenta `maximo_por_r` e `sobreposicoes` ao CSV. Se o observador não estiver de pé, o Sync segue normalmente e imprime `SEM_OBSERVADOR`. Com `OBSERVADOR=0`, o Sync nem tenta conectar.

## Testes de queda

Todo teste de queda acontece no pedido `1-5`, que vai sempre para o R5.

| Cenário | O que acontece |
| --- | --- |
| `normal` | Ninguém cai. Serve de controle. |
| `ocioso` | O script mata o dono do R5 antes de iniciar os clientes. Um backup vira dono antes do primeiro pedido. |
| `recebido` | O dono do R5 morre ao receber o `1-5`, antes de gravar. O cliente fica sem resposta, reenvia, e o novo dono grava. |
| `propagacao` | O dono grava o `1-5`, mas um backup (`dono % 3 + 1`) morre antes de copiar. Faltou a confirmação da cópia, então o Sync recebe `IndeterminateOperationStateException` e não responde `COMMITTED`. O cliente reenvia e o Store responde `REPETIDO`. É o caso mais difícil. |

Nos casos `recebido` e `propagacao`, o script arma o Store escolhido mandando a palavra do cenário pela entrada padrão. O Store responde `ARMADO` e, quando o `1-5` chega, chama `Runtime.halt(33)`, que mata a JVM naquele ponto exato. Assim a falha acontece sempre no mesmo lugar e o teste é repetível.

Depois da carga, o Store que caiu volta na mesma porta (log `retorno`). Ele volta vazio, porque não há disco, e recebe os dados dos outros. O script espera `PING 3 true` em cada membro, ou seja, 3 membros e `isClusterSafe`, e então pede o estado aos três (arquivos `.final`). Consulta a cada 500 ms, com limite de 100 s para estabilizar e 90 s por resposta de controle.

## Como os resultados são conferidos

Cada pasta de rodada tem os logs de todos os processos e as leituras finais.

| Arquivo | Conteúdo |
| --- | --- |
| `cliente1.log` … `cliente5.log` | `ENVIO`, `DESCONHECIDO` (sem resposta, vai reenviar), `COMMITTED ... resposta_ms=` e `FIM`. |
| `sync1.log` … `sync5.log` | `ACQUIRE R5 1-5 fence=.. dono=..`, `GRAVADO`, erros de backup e as linhas `PAR` e `LOCK_PAR`. |
| `store1.log` … `store3.log`, `retorno.log` | `PRONTO`, `ARMADO`, `APLICADO R5 1-5 versao=5 copia=true/false`, `REPETIDO`, `QUEDA`. Portas 5801, 5802 e 5803. `retorno` é o Store que caiu e voltou. |
| `*.final` | Leitura final de cada Store: `ESTADO <R> <partição> <porta do dono> <histórico>`. |
| `observador.log` | Cada `BEGIN`/`END`, eventuais `VIOLACAO` e o `RESUMO`. |
| `queda.log` | Só no cenário `ocioso`: o instante em que o dono foi morto. |
| `pedidos.csv` | Gerado pelo verificador: cada pedido, se foi confirmado, quantas vezes aparece e a situação. |

O `verificar.py`:

1. Exige que as três leituras finais existam e sejam iguais. Se faltar uma ou houver diferença, a rodada fica como desconhecida (`?`).
2. Junta todos os `COMMITTED` dos clientes.
3. Conta cada id no histórico. **Perda** é um id confirmado que não está lá. **Extra** é cada ocorrência além da primeira.
4. Calcula a **mediana** e o **p95** do tempo até a confirmação, incluindo reenvios. O p95 usa a posição arredondada para cima.
5. Calcula o **tempo sem atender**, da última confirmação antes da queda até a primeira depois, e o **tempo de recuperação**, da queda até essa primeira confirmação. No cenário `ocioso` não existe confirmação antes da queda, então os dois tempos contam da queda e incluem ligar os clientes.

Os relógios são do mesmo computador. Esses tempos incluem pausas da carga e não isolam o tempo interno de promoção do backup.

## Resultados

### Bateria principal

[`resultados/cinco-r.csv`](resultados/cinco-r.csv): 12 rodadas (4 cenários × 3), 600 pedidos confirmados, 66 reenvios, **nenhuma perda e nenhuma duplicação**. Medianas por cenário:

| Cenário | Reenvios | Latência mediana | Latência p95 | Tempo sem atender | Tempo de recuperação |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sem queda | 10 | 12 ms | 5,5 s | – | – |
| Dono cai antes da carga | 10 | 10 ms | 5,0 s | 5,2 s* | 5,2 s* |
| Dono cai no meio da carga | 21 | 10,5 ms | 4,3 s | 18 ms | 4 ms |
| Backup cai durante a cópia | 25 | 11,5 ms | 5,1 s | 166 ms | 2 ms |

\* Sem confirmação antes da queda: o tempo conta da queda e inclui ligar os clientes.

O p95 fica perto de 4–5 s porque inclui os pedidos que esperaram o tempo limite de 4 s e foram reenviados. Parte desses reenvios é do primeiro pedido de cada cliente, enquanto a sessão do CP Subsystem ainda está aquecendo.

### Backups e pedidos em par

[`resultados/versao-simples`](resultados/versao-simples):

- **Sem backup:** com o dono do R5 caindo, 14 dos 50 pedidos confirmados sumiram. O Store que caiu era dono de R3, R4 e R5, e perdeu 5 + 5 + 4 pedidos. O R5 perdeu só 4 porque o `1-5` foi reenviado ao novo dono.
- **Com 2 backups síncronos:** os 50 pedidos ficaram no histórico.
- **Pedidos em par:** os dois ensaios confirmaram 100 pedidos e produziram 200 incrementos, sem deadlock. No ensaio de interrupção, o reenvio do `1-5` aparece como `REPETIDO` no primeiro R e é gravado no segundo.

### Com o observador

As rodadas em `resultados/` são anteriores ao observador. Rodando de novo a bateria completa com o observador (um de cada cenário e os dois ensaios em par), todas as rodadas tiveram 50 confirmados, 0 perdas e 0 repetidos. O observador marcou `maximo_por_r=1` e `sobreposicoes=0` em todas, com até 5 Rs sendo escritos ao mesmo tempo nos pedidos simples e até 4 nos pares.

### Slides

[Apresentação em PDF](slides/apresentacao.pdf) e [fonte LaTeX](slides/apresentacao.tex). Para compilar, rode `pdflatex apresentacao.tex` duas vezes dentro de `slides/`.

## O que COMMITTED garante e limitações

Com três membros estáveis, uma escrita nova envolve o dono e os dois backups. Durante uma queda, com dois membros, cabe apenas um backup. A confirmação segue o conjunto de backups que o Hazelcast atribuiu à operação, e não exige três processos vivos. Um reenvio que encontra o id já registrado devolve a posição existente.

A opção `hazelcast.client.operation.fail.on.indeterminate.state=true` faz o cliente do Store avisar resultado incerto quando falta a confirmação de um backup. O Sync trata isso como erro e não manda `COMMITTED`. Quem resolve a dúvida é o reenvio do cliente com o mesmo id.

Divisão de responsabilidades:

- **Hazelcast:** lock (CP Subsystem), distribuição das partições, cópia para os backups, detecção da queda e promoção do backup a dono.
- **Nosso código:** ordem global dos locks nos pares, conferência do id antes de gravar, reenvio com o mesmo id, só responder `COMMITTED` depois da confirmação das cópias, observador e injeção de falhas.

Limitações:

- Tudo fica em memória. Não há gravação em disco, e os logs servem só para análise.
- Tudo roda em um computador. Partição de rede e perda da máquina inteira ficam fora do teste.
- Só o Store cai. A queda do Sync (família F1) fica fora do escopo: um Sync poderia perder a sessão e voltar a escrever com um fence antigo, e o Store não valida esse fence. Para cobrir F1 seria preciso rejeitar escritas atrasadas no próprio recurso.
- `PING` mede a visão de um membro e não garante que toda operação futura terá sucesso.

## Estrutura do repositório

```
src/
  Main.java           ponto de entrada: store, sync, cliente ou observador
  ClusterStore.java   membro do Store: IMap com backups, comandos estado/ping e falha armada
  ClusterSync.java    Sync: locks, escrita simples e em par, avisos ao observador
  Atualizacao.java    EntryProcessor que grava o id só se ainda não estiver no histórico
  Cliente.java        cliente com tempo limite e reenvio com o mesmo id
  Observador.java     conta quantos Syncs estão dentro de cada R
scripts/
  executar.py         rodadas com um R por pedido e os cenários de queda
  verificar.py        confere perdas, extras, latências, tempos e observador
  pares.py            ensaios com dois Rs por pedido
  experimentos.py     sem backup × dois backups
  testar.py           testes do verificador
  painel.py           servidor do painel web
  painel.html         página do painel
  graficos.py         página de gráficos dos experimentos antigos
lib/                  Hazelcast 5.4.0
resultados/           rodadas gravadas usadas nos slides e experimentos anteriores
slides/               apresentação em PDF e LaTeX
```

Pastas geradas e ignoradas pelo git: `bin/` (compilação), `rodadas/` (rodadas novas) e `laboratorio/` (rodadas arquivadas pelo painel).

## Referências

- [Backups e leituras locais no Hazelcast 5.4](https://docs.hazelcast.com/hazelcast/5.4/data-structures/backing-up-maps)
- [EntryProcessor no Hazelcast 5.4](https://docs.hazelcast.com/hazelcast/5.4/computing/entry-processor)
- [Interface EntryProcessor da versão usada](https://github.com/hazelcast/hazelcast/blob/v5.4.0/hazelcast/src/main/java/com/hazelcast/map/EntryProcessor.java)
- [FencedLock e CP Subsystem no Hazelcast 5.4](https://docs.hazelcast.com/hazelcast/5.4/data-structures/fencedlock)
