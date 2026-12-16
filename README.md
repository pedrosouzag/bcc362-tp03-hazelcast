# BCC362 • TP3 • Replicação com Hazelcast

O cliente pede uma escrita. O Sync decide quem entra. O Store guarda o histórico de cada R em memória e replica a entrada. A pergunta do teste é o que acontece se um processo cair depois que recebeu o pedido e o cliente ainda não souber o resultado.

Seguimos a trilha B3 e a família F2 do [enunciado do TP3](https://docs.google.com/document/d/1brJz4eT_OHCYH1qLgmwieLMsXmCMrIEnNvxXAHxNSf4/edit). O texto pede um R. Como o professor pediu mais recursos no TP2, a quantidade continua configurável. Cada R tem seu próprio lock e seu próprio histórico.

## Onde está o código

A branch desta versão é `main`. Em [src/](src/) ficam os processos Java. Em [scripts/](scripts/) ficam os programas Python para executar, testar e verificar os experimentos e gerar gráficos. Rode os comandos da raiz do repositório.

## Seminário com cinco recursos

A [apresentação em Beamer](slides/apresentacao.pdf) acompanha R1 a R5 durante a carga e as falhas. O [fonte LaTeX](slides/apresentacao.tex) contém os diagramas e as notas de fala. Na [bateria principal com cinco recursos](resultados/cinco-r.csv), registramos 600 confirmações e 66 reenvios em 12 rodadas. Cada histórico terminou com dez IDs distintos por recurso, sem perdas.

Para verificar os logs salvos, rode `python scripts/verificar.py resultados/cinco-r`. Para executar novamente em uma pasta rodadas sem nomes de teste repetidos, use `python scripts/executar.py 5 3 normal recebido propagacao ocioso`.

Na [primeira queda durante a replicação](resultados/cinco-r/r5-propagacao-1), subtraímos o horário da queda em store3.log do primeiro FIM de cada recurso após a queda. Os tempos de R1 a R5 foram 5105, 3, 5280, 2 e 5051 ms. O tempo de 5058 ms do pedido 1-5 conta desde o envio, 7 ms antes da queda. São medidas de resposta dos clientes, não tempos internos de promoção.


## Pedidos com dois recursos

O modo opcional `PEDIDOS_EM_PAR=1` traz ao TP3 a extensão de múltiplos recursos proposta no enunciado do TP2. O protocolo aceita `WRITE <id> R1 R2` e `WRITE <id> R2 R1`. Os clientes ímpares e pares pedem o mesmo par em ordens diferentes. O Sync obtém o lock de menor número primeiro e solta os dois em ordem inversa usando blocos `finally`. Cada escrita usa o mesmo ID e passa pelo EntryProcessor do recurso escolhido.

O Sync envia `COMMITTED` quando as duas escritas terminam. Existe um intervalo em que a primeira chave já pode ter sido escrita e a segunda ainda não. Se a conexão cair nesse intervalo, o mesmo ID e o mesmo par devem ser reenviados. A chave que já contém o ID ignora a repetição e a outra recebe o incremento. Se o cliente esgotar as tentativas, o pedido pode continuar parcial. Essa recuperação pressupõe que o Store preserve o histórico de deduplicação.

Depois de compilar na raiz, use os comandos abaixo com as portas do projeto livres. Mova os resultados antigos de rodadas caso queira repetir os nomes.

```sh
python scripts/pares.py
python scripts/pares.py store
```

A primeira execução faz três rodadas normais e três com um corte controlado entre as escritas de `1-5`. O corte fecha a conexão do cliente uma vez. A segunda execução derruba um backup de R1 durante a escrita desse mesmo pedido. O verificador exige os 50 pedidos confirmados por rodada, confere a ordem efetiva das duas aquisições e compara os três históricos finais com as chaves pedidas pelos clientes.

Os [logs das rodadas com pares](resultados/pares) incluem os IDs, os locks e a resposta do cliente. Nas seis rodadas principais, os 300 pedidos produziram exatamente 600 incrementos, com 23 reenvios. Na rodada adicional com queda de um backup, os 50 pedidos produziram 100 incrementos, com 10 reenvios.
## Versão com vários Rs

Cada recurso tem um lock e um histórico. A posição de cada pedido no histórico dá a versão, e o número de pedidos dá o contador. Clientes em Rs diferentes podem trabalhar ao mesmo tempo. O Store trata uma entrada por vez no método process de Atualizacao.java.

Para rodar os experimentos extras, abra o terminal na raiz do projeto com Java 21 e Python 3. Não rode duas baterias ao mesmo tempo.

```sh
javac -encoding UTF-8 -cp "lib/*" -d bin src/*.java
python scripts/testar.py
python scripts/experimentos.py 1
```

O número 1 identifica a repetição. Use 2 na próxima vez para preservar os logs. A saída mostra quais Stores estão ativos, o contador e o dono de cada R, os reenvios e as perdas. Os dados ficam em rodadas. Para conferir os testes já salvos no repositório e gerar os gráficos, use os comandos abaixo.

```sh
python scripts/verificar.py resultados/extras
python scripts/graficos.py resultados/extras.csv
```

Abra [graficos.html](resultados/graficos.html) no navegador ou veja a [tabela](resultados/extras.csv) no GitHub. O segundo comando lê a tabela já salva. Para usar dados novos, redirecione a saída de verificar.py para um CSV em UTF-8 e passe esse arquivo a graficos.py.

### O que aconteceu nas dez rodadas extras

Os clientes receberam 550 confirmações de pedidos distintos dentro das respectivas rodadas. O reenvio proposital não gerou outro incremento em nenhuma delas. Com dez clientes e dez recursos, os 100 pedidos apareceram uma vez cada, todos no R sorteado.

Na [rodada sem backup](resultados/extras/r5-c5-sem-dono-1/recursos.csv), o Store 1 era dono de R1 e R2 e caiu depois de 25 pedidos. Sumiram quatro IDs de R1 e cinco de R2. Os clientes chegaram a receber 50 confirmações e o histórico terminou com 41 pedidos. Nas demais rodadas não observamos perdas, inclusive na [queda de dois membros](resultados/extras/r5-c5-duplo-dupla-1/recursos.csv) com dois backups síncronos.

### Como os experimentos funcionam

O cliente sorteia o recurso com semente 362 mais o seu ID. Ele escolhe o R antes do laço de tentativas. A mensagem `WRITE 1-5 R1` significa que o cliente 1 quer aplicar o quinto pedido em R1. Todo reenvio conserva o ID e a chave. A deduplicação é por recurso e pressupõe esse comportamento dos clientes.

Primeiro, cinco clientes usam 1, 3, 5 e 10 recursos. Depois, dez clientes usam dez recursos. Os cinco Syncs continuam ativos. O cliente 6 usa o mesmo Sync que o 1, o 7 usa o mesmo que o 2 e assim por diante. Cada Sync atende uma conexão por vez.

Depois, com cinco clientes e cinco Rs, o script derruba o dono do recurso sorteado para 1-5. Repete o cenário sem backup, com um síncrono, com dois síncronos e com dois assíncronos. Por fim, com dois backups síncronos, pede o encerramento de dois processos seguidos antes de esperar que terminem.

Em todas as rodadas, os clientes param após o quinto pedido. O script reenvia 1-5 pelo mesmo Sync e guarda a resposta em repeticao.log. Cada arquivo .antes registra os pedidos antes da queda, .depois mostra o fim da carga e .final mostra o estado após a reintegração. O verificador gera pedidos.csv e recursos.csv. Este último indica as mudanças de dono, os IDs perdidos e os pedidos gravados fora do R sorteado.

Os experimentos extras são uma rodada por configuração. A pausa dá tempo para a replicação assíncrona avançar. Mesmo que o teste termine sem perdas, isso não garante que uma falha imediatamente após a confirmação preserve os dados. Quando faltam backups, uma leitura pode ir ao dono. Leituras iguais nos três processos não provam que existam três cópias locais.

## Experimentos do enunciado

Os comandos a seguir mantêm a distribuição circular da primeira versão, sem sorteio. Os três momentos de falha usam o mapa configurado com dois backups síncronos.

## Como executar

Testado no Windows com Amazon Corretto 21.0.13, Python 3.12.10 e Hazelcast 5.4.0. Java e javac devem estar no PATH. O Python só usa a biblioteca padrão. O JAR veio do [TP2](https://github.com/pedrosouzag/bcc362-tp02-hazelcast). A soma SHA-256 está em lib. Consulte a [licença desta versão](https://github.com/hazelcast/hazelcast/blob/v5.4.0/LICENSE). O teste usa a distribuição comunitária sem chave Enterprise.

Na raiz do projeto, com as portas 5701–5705, 5801–5803 e 6001–6005 livres, execute uma linha por vez.

```sh
javac -encoding UTF-8 -cp "lib/*" -d bin src/*.java
python scripts/testar.py
python scripts/executar.py 1 3 normal recebido propagacao ocioso
python scripts/verificar.py rodadas
```

O primeiro número é a quantidade de recursos. O segundo é o número de repetições de cada cenário. Para testar três recursos em uma rodada sem falha, use `python scripts/executar.py 3 1 normal`. Execute uma bateria por vez. O script cria uma pasta por rodada e recusa sobrescrever resultados. Renomeie a pasta rodadas antes de repetir a mesma bateria. Para conferir os dados já coletados, use `python scripts/verificar.py resultados`.

## Caminho do pedido 1-5

1. O cliente 1 envia `WRITE 1-5` ao Sync 1 pela porta 6001. Cada um dos cinco clientes envia dez pedidos com 150 ms de intervalo. Cliente.java também aceita de 10 a 50.
2. O Sync calcula o número de R pelo resto da divisão de cliente + sequência − 2 pelo total de recursos, mais um. Com três recursos, 1-5 vai para R2. Toda tentativa usa a mesma chave.
3. Os cinco processos do Sync formam um cluster com cinco membros CP. O Sync obtém o FencedLock de R e registra o token. Libera o lock em finally, inclusive se a escrita falhar.
4. Cada Sync é também um cliente do outro cluster, o Store. O cliente Hazelcast conhece três endereços e usa a tabela de partições para localizar o dono da chave. Quem recebe o pedido no socket do Sync não precisa saber qual Store é o dono.
5. O dono executa Atualizacao.process na thread da partição. A entrada é uma sequência de IDs separados por vírgula. O contador é o tamanho dessa sequência. A posição de cada ID é sua versão. Se 1-5 já ocupa a posição 21, o método devolve 21. Caso contrário, acrescenta o ID e grava a entrada inteira. Busca e alteração fazem parte da mesma operação. A busca linear basta para os 50 pedidos.
6. O backup executa a mesma regra. O Sync só envia `COMMITTED 1-5` depois que executeOnKey retorna com sucesso e o lock é liberado. O cliente registra a confirmação recebida.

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

## Resultados anteriores com um recurso

Nas 12 rodadas com um recurso houve 600 confirmações, 48 reenvios e nenhum efeito duplicado ou confirmado ausente no histórico final. Na primeira rodada de propagação, o dono registrou 1-5 na posição 21. A queda do backup impediu a confirmação inicial. O reenvio recuperou a posição 21. Houve cinco reenvios até na referência sem falha. A carga inclui a abertura das sessões e não separa aquecimento.

Na rodada adicional com três recursos foram 17, 17 e 16 pedidos. Essa rodada inclui os ajustes finais de validação do cliente e o aviso de tentativas esgotadas. Nas 12 anteriores, nenhum cliente esgotou as tentativas.

Consulte a [tabela por rodada](resultados/resumo.csv), os [logs](resultados), a [apresentação em PDF](slides/apresentacao.pdf) e o [fonte LaTeX](slides/apresentacao.tex). Para gerar o PDF, execute `pdflatex apresentacao.tex` duas vezes dentro de `slides/`. O fonte inclui os desenhos em TikZ e as notas de fala. A versão anterior em Marp permanece em `docs/`.
