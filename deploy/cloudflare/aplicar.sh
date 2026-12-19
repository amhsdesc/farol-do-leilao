#!/usr/bin/env bash
# Prepara a pasta web/ para rodar na Cloudflare. Rode SOMENTE numa branch de migração (nunca na master):
#   git checkout -b migracao-cf && bash deploy/cloudflare/aplicar.sh
# Faz: instala o adaptador, copia a configuração, aplica o patch do banco/login e cria os comandos cf:*.
set -euo pipefail
raiz="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$raiz"

if [ "$(git rev-parse --abbrev-ref HEAD)" = "master" ]; then
  echo "Recuse: você está na master. Crie uma branch antes." >&2; exit 1
fi
git apply --check deploy/cloudflare/web-cloudflare.patch   # falha se web/lib/db.ts ou web/auth.ts mudaram desde o teste
git apply deploy/cloudflare/web-cloudflare.patch

cp deploy/cloudflare/wrangler.jsonc web/wrangler.jsonc
cp deploy/cloudflare/open-next.config.ts web/open-next.config.ts
grep -qxF ".dev.vars" web/.gitignore 2>/dev/null || printf '\n.dev.vars\n.open-next\n.wrangler\n' >> web/.gitignore

cd web
npm install @opennextjs/cloudflare@latest
npm install --save-dev wrangler@latest
npm pkg set scripts.cf:build="opennextjs-cloudflare build"
npm pkg set scripts.cf:preview="opennextjs-cloudflare build && opennextjs-cloudflare preview"
npm pkg set scripts.cf:deploy="opennextjs-cloudflare build && opennextjs-cloudflare deploy"
npx tsc --noEmit
echo "Pronto. Próximo: docs/migracao-cloudflare.md, fase 2."
