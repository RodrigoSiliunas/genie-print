# Changelog

Todas as mudanças relevantes deste projeto são documentadas aqui.

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/)
e o projeto adota o [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [1.1.0] - 2026-07-02

### Adicionado
- **Re-execução rápida (`--again`)** — repete a última execução com exatamente
  as mesmas opções (host, destino, pasta, modo, dry-run…), sem preencher nada de
  novo. Flags explícitas ainda sobrescrevem as salvas
  (`--again --dest //outro//caminho`). O assistente também oferece o atalho
  **"Repetir última execução?"** logo na abertura.
- **`AGENTS.md` idempotente** — na primeira execução, envia um `AGENTS.md` de
  contexto pra pasta remota, pro agente que roda no SSH entender o que é aquela
  pasta. Se já existir lá, não sobrescreve.
- **Log de arquivo sempre ligado** — um `.genie-print.log` rotativo é gravado na
  pasta monitorada, registrando tempos de upload e falhas de `ssh`/`scp` pra uma
  travada ficar diagnosticável depois, mesmo quando o console está bloqueado.
- **Banner de destaque** no README.

### Corrigido
- **Windows: o watcher congelava ao clicar/selecionar texto no console** — o
  modo QuickEdit do console pausa toda escrita e trava o loop principal, o
  watcher e o poller de clipboard de uma vez. Agora o QuickEdit é desligado no
  startup.
- **Windows: o watcher morria ou pendurava em SSH instável** — todo `ssh`/`scp`
  passa a rodar com `BatchMode=yes`, `ConnectTimeout` e `ServerAlive*`, e no
  timeout a árvore inteira de processos é encerrada (um `ssh.exe` neto segurava
  o pipe de saída e travava o subprocess pra sempre). Host inalcançável agora
  falha rápido em vez de pendurar a thread do watcher.

### Alterado
- **O modo `--sync` reutiliza o upload endurecido** — cada arquivo é enviado
  pelo mesmo `transport.upload` do watcher (com todo o hardening de SSH e o kill
  de árvore de processos), em vez de um uploader `scp` próprio e duplicado.

### Removido
- **`SCPTransport.exists()`** — sem uso em produção desde que o `sync` passou a
  fazer um único `list_remote()` em lote e checar pertinência em memória.
- **`start_watcher.sh` e `sync_images.sh`** — substituídos pelo `genie-print.sh`,
  que já faz o bootstrap do venv e repassa qualquer flag
  (ex.: `./genie-print.sh --sync`).
- **`IMAGE_EXTENSIONS` do `config.example.sh`** — configuração morta; a lista
  real de extensões vive no `imgwatcher/config.py`.

## [1.0.0] - 2026-05-13

- Versão inicial: ponte local→VPS que observa uma pasta local, renomeia novas
  imagens pra `Image #N` (N = maior número existente + 1) e as envia via SCP pra
  um host remoto, pra serem lidas pelo Claude Code rodando por SSH. Já incluía os
  modos watcher (watchdog/polling), sync único, dry-run, assistente interativo e
  monitoramento de clipboard.

[1.1.0]: https://github.com/RodrigoSiliunas/genie-print/releases/tag/v1.1.0
[1.0.0]: https://github.com/RodrigoSiliunas/genie-print/releases/tag/v1.0.0
