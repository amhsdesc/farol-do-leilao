#!/usr/bin/env bash
# Teste rápido do site no ar. Uso: bash deploy/cloudflare/smoke-test.sh https://farol-web.SEU-USUARIO.workers.dev
# Só faz leituras (GET). Compara tempos e códigos; o esperado está na coluna da direita.
set -u
base="${1:?informe a URL base}"
ok=0; falha=0
t() { # rota  código-esperado
  read -r cod tempo < <(curl -s -o /dev/null -w "%{http_code} %{time_total}" "$base$1")
  if [ "$cod" = "$2" ]; then ok=$((ok+1)); s="ok  "; else falha=$((falha+1)); s="FALHA"; fi
  printf "%s %-22s %s  %ss  (esperado %s)\n" "$s" "$1" "$cod" "$tempo" "$2"
}
t / 200
t /robots.txt 200
t /sitemap.xml 200
t /opengraph-image 200
t /termos 200
t /privacidade 200
t /entrar 200
t /fontes 404            # só administradores
t /api/pontos 200
t /api/imoveis 200
t /api/auth/providers 200
t /api/auth/session 200
t /conta 307             # sem login, manda para /entrar
echo "---- $ok ok, $falha falhas"
[ "$falha" -eq 0 ]
