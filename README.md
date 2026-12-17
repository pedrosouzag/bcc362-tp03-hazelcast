# BCC362 · TP3 · Replicação com Hazelcast

Cinco clientes enviam pedidos por TCP a cinco processos do Cluster Sync. O Sync usa um `FencedLock` por recurso. Três membros do Cluster Store guardam R1 a R5 no `IMap` chamado `recursos`. Cada chave contém o histórico de IDs. O contador corresponde ao tamanho desse histórico.

Seguimos a trilha B3 e a família F2 do [enunciado do TP3](https://docs.google.com/document/d/1brJz4eT_OHCYH1qLgmwieLMsXmCMrIEnNvxXNSf4/edit).

## Como executar

Use JDK 21 e Python 3 na raiz do repositório. O ambiente usa Hazelcast 5.4.0 e as portas 5701–5705, 5801–5803, 6001–6005. Rode um script por vez.

```sh
javac -encoding UTF-8 -cp "lib/*" -d bin src/*.java
python scripts/testar.py
python scripts/executar.py 5 3 normal recebido propagacao ocioso
python scripts/pares.py
python scripts/experimentos.py
```

- `executar.py` roda a carga principal com um R por pedido e dois backups síncronos. O primeiro argumento indica os cinco recursos. O segundo define quantas vezes cada cenário roda.
- `pares.py` roda dois ensaios com dois Rs por pedido. O primeiro segue normalmente. No segundo, o Sync interrompe o pedido `1-5` entre as duas escritas.
- `experimentos.py` compara a queda do dono de R5 sem backup e com dois backups síncronos.

Os resultados novos ficam em `rodadas/`. Mova essa pasta antes de repetir a mesma bateria. Para a carga de um R por pedido, use `python scripts/verificar.py rodadas` para conferir os resultados. O verificador comum pula as rodadas com pares, que têm a própria conferência, pois cada ID deve aparecer em duas chaves.

## Como os pedidos usam os Rs

A carga principal alterna entre R1 e R5 em ordem circular. Cada cliente envia `WRITE <id>` ao seu Sync. Para escolher a chave de modo explícito, envie `WRITE <id> R1`. O modo em par envia, por exemplo, `WRITE <id> R1 R2` ou `WRITE <id> R2 R1`. Os cinco clientes exercitam as duas ordens sobre os mesmos locks.

O Sync pega o lock de menor número primeiro e libera os dois em ordem inversa com `finally`. Mantém ambos durante as escritas. Cada escrita usa `executeOnKey`, que procura o ID e só grava se ele ainda estiver ausente naquela chave.

O Sync envia `COMMITTED` depois das duas escritas no modo em par. Se a conexão cair entre elas, reenviar o mesmo ID e o mesmo par aplica o efeito que faltou. As escritas são atômicas por chave. Se o cliente parar de tentar após a primeira escrita, a operação pode ficar parcial.

## Resultados e slides

- [Bateria principal com cinco Rs](resultados/cinco-r.csv). Em 12 rodadas, 600 pedidos confirmados, 66 reenvios, nenhuma perda ou duplicação observada.
- [Versão simplificada](resultados/versao-simples). Os dois ensaios em par confirmaram 100 pedidos e produziram 200 incrementos. Na queda do dono, 14 dos 50 pedidos confirmados desapareceram sem backup. Com dois backups, os 50 ficaram no histórico.
- [Apresentação em PDF](slides/apresentacao.pdf) e [fonte LaTeX](slides/apresentacao.tex). Compile duas vezes com `pdflatex apresentacao.tex` dentro da pasta `slides/`.

## O que COMMITTED garante

O mapa recursos usa 17 partições no experimento, dois backups síncronos e zero assíncronos. Com três membros estáveis, uma escrita nova envolve o dono e os dois backups. Durante a queda, com só dois membros disponíveis, cabe apenas um backup. A confirmação segue o conjunto de backups que o Hazelcast atribuiu à operação. Ela não exige três processos vivos. Um reenvio que encontra o ID já registrado devolve a versão existente.

A opção `hazelcast.client.operation.fail.on.indeterminate.state=true` faz o cliente do Store sinalizar resultado incerto quando faltam confirmações esperadas. O Sync encerra o socket em caso de erro. Após 4 s sem resposta ou uma falha de comunicação, o cliente espera 300 ms e repete o ID, até oito tentativas. A consulta ao histórico final resolve a dúvida. Não há gravação em disco. Os logs servem para análise e não restauram o mapa.

O FencedLock usa CP. O IMap usa o mecanismo de partições e backups do Hazelcast. Uma partição de rede ou a perda do computador inteiro fica fora do teste. Na família F1, um Sync poderia perder a sessão e voltar a escrever com token antigo. Aqui o Store não valida esse token. Para cobrir F1 seria necessário rejeitar escritas atrasadas no próprio recurso.

## Como provocar as quedas

| Cenário | Ponto de interrupção |
| --- | --- |
| normal | Todos os processos seguem até o fim. |
| ocioso | O script encerra o dono antes de iniciar os clientes. |
| recebido | O dono interrompe a JVM ao entrar em process para 1-5, antes de ler a entrada. |
| propagacao | Um dos dois backups interrompe a JVM ao receber 1-5, antes de aplicar a cópia. |

Os dois últimos casos usam Runtime.halt(33) somente na JVM armada pela entrada padrão. O processo que caiu volta na mesma porta depois da carga. O script espera três membros e isClusterSafe em cada um antes de comparar as leituras. Consulta a cada 500 ms, com limite de 100 s para estabilização e 90 s por resposta de controle. PING mede a visão do membro e não garante que toda operação futura terá sucesso.

## Como ler os resultados

Cada pasta contém os logs dos clientes, do Sync e do Store. Em ESTADO aparecem recurso, partição, porta do dono e histórico. As portas dos arquivos store1, store2 e store3 são 5801, 5802 e 5803. O arquivo retorno representa a porta que caiu. Em APLICADO, copia=true identifica quem executou o backup. Com readBackupData habilitado, cada membro pode ler a própria cópia. As três leituras finais confrontam o conteúdo visível pela API, sem inspecionar a memória interna do Hazelcast.

O verificador compara as três leituras e gera pedidos.csv. Se faltar uma leitura ou houver divergência, marca a situação como desconhecida. Caso contrário, conta cada ID no histórico e cruza com os COMMITTED dos clientes. Uma perda é um ID confirmado ausente. Extras são ocorrências além da primeira.

A mediana e o p95 usam o tempo até a confirmação, incluindo reenvios. O p95 usa a posição arredondada para cima. O intervalo sem atendimento vai da última confirmação anterior à queda até a primeira posterior. A recuperação vai da queda até essa primeira confirmação. Sem confirmação anterior, usamos o instante da queda como início dos dois tempos. No cenário ocioso isso inclui iniciar os clientes. Os relógios são do mesmo computador. Esses valores incluem pausas da carga e não isolam o tempo interno de promoção.

## Referências

- [Backups e leituras locais no Hazelcast 5.4](https://docs.hazelcast.com/hazelcast/5.4/data-structures/backing-up-maps)
- [EntryProcessor no Hazelcast 5.4](https://docs.hazelcast.com/hazelcast/5.4/computing/entry-processor)
- [Interface EntryProcessor da versão usada](https://github.com/hazelcast/hazelcast/blob/v5.4.0/hazelcast/src/main/java/com/hazelcast/map/EntryProcessor.java)

## Histórico de experimentos

As cargas anteriores e os gráficos associados continuam em [resultados](resultados).
